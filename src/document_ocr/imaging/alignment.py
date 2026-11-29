"""Contour-based document alignment. Never silently substitute a resize for detection."""

import math
from dataclasses import dataclass

import cv2
import numpy as np

from document_ocr.config import AlignmentSettings
from document_ocr.errors import DocumentError, ErrorCode


@dataclass
class Alignment:
    image: np.ndarray
    score: float | None
    aspect_score: float
    source_width: float
    source_height: float


@dataclass
class Candidate:
    points: np.ndarray
    area_fraction: float
    rectangularity: float
    edge_support: float


def order_corners(points: np.ndarray) -> np.ndarray:
    pts = np.asarray(points, dtype=np.float32).reshape(4, 2)
    if len(np.unique(pts, axis=0)) != 4:
        raise ValueError("corners must be distinct")
    # Angular ordering avoids duplicate corners from the common sum/difference shortcut.
    center = pts.mean(axis=0)
    angles = np.arctan2(pts[:, 1] - center[1], pts[:, 0] - center[0])
    pts = pts[np.argsort(angles)]
    pts = np.roll(pts, -int(np.argmin(pts[:, 0] + pts[:, 1])), axis=0)
    if cv2.contourArea(pts) < 4 or not cv2.isContourConvex(pts.reshape(-1, 1, 2)):
        raise ValueError("invalid quadrilateral")
    return pts  # top-left, top-right, bottom-right, bottom-left in image coordinates


def _dimensions(points: np.ndarray) -> tuple[float, float]:
    tl, tr, br, bl = points
    return (
        max(float(np.linalg.norm(tr - tl)), float(np.linalg.norm(br - bl))),
        max(float(np.linalg.norm(bl - tl)), float(np.linalg.norm(br - tr))),
    )


def _aspect_score(actual: float, expected: float, tolerance: float) -> float:
    if actual <= 0 or expected <= 0:
        return 0.0
    difference = abs(math.log(actual / expected))
    limit = math.log1p(tolerance)
    return max(0.0, 1.0 - difference / limit)


def find_candidates(image: np.ndarray, settings: AlignmentSettings) -> list[Candidate]:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 50, 150)
    kernel = np.ones((3, 3), dtype=np.uint8)
    closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel, iterations=2)
    masks = []
    if "edges" in settings.strategies:
        masks.append(closed)
    if "threshold" in settings.strategies:
        _, mask = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
        masks.extend([mask, cv2.bitwise_not(mask)])
    height, width = gray.shape
    area = float(width * height)
    candidates = []
    seen = set()
    for mask in masks:
        contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            fraction = abs(cv2.contourArea(contour)) / area
            if not settings.min_area_fraction <= fraction <= settings.max_area_fraction:
                continue
            perimeter = cv2.arcLength(contour, True)
            for epsilon in (0.015, 0.025, 0.04):
                poly = cv2.approxPolyDP(contour, epsilon * perimeter, True)
                if len(poly) != 4 or not cv2.isContourConvex(poly):
                    continue
                try:
                    points = order_corners(poly)
                except ValueError:
                    continue
                signature = tuple(np.round(points.flatten() / 4).astype(int))
                if signature in seen:
                    continue
                seen.add(signature)
                # Edge-clipped pages cannot establish a complete document boundary.
                on_border = (
                    (points[:, 0] <= 1)
                    | (points[:, 0] >= width - 2)
                    | (points[:, 1] <= 1)
                    | (points[:, 1] >= height - 2)
                )
                if int(on_border.sum()) >= 2:
                    continue
                w, h = _dimensions(points)
                if min(w, h) < 10:
                    continue
                vectors = np.roll(points, -1, axis=0) - points
                norms = np.linalg.norm(vectors, axis=1)
                angle_quality = []
                for i in range(4):
                    cosine = abs(
                        float(
                            np.dot(vectors[i], vectors[(i + 1) % 4])
                            / (norms[i] * norms[(i + 1) % 4])
                        )
                    )
                    angle_quality.append(max(0.0, 1.0 - cosine))
                border = np.zeros_like(edges)
                cv2.polylines(border, [points.astype(np.int32)], True, 255, 3)
                edge_pixels = cv2.dilate(edges, kernel, iterations=2)
                support = float(np.count_nonzero((border > 0) & (edge_pixels > 0))) / max(
                    1, int(np.count_nonzero(border))
                )
                candidates.append(
                    Candidate(points, fraction, float(np.mean(angle_quality)), support)
                )
                break
    return candidates


def align_detect(
    image: np.ndarray,
    ref_width: int,
    ref_height: int,
    settings: AlignmentSettings,
    candidates: list[Candidate] | None = None,
) -> Alignment:
    candidates = find_candidates(image, settings) if candidates is None else candidates
    expected = ref_width / ref_height
    ranked = []
    for candidate in candidates:
        w, h = _dimensions(candidate.points)
        aspect = _aspect_score(w / h, expected, settings.aspect_tolerance)
        if aspect <= 0:
            continue
        area_score = min(1.0, candidate.area_fraction / 0.60)
        score = (
            0.25 * area_score
            + 0.35 * aspect
            + 0.25 * candidate.rectangularity
            + 0.15 * candidate.edge_support
        )
        ranked.append((score, aspect, w, h, candidate))
    if not ranked:
        raise DocumentError(
            ErrorCode.DOCUMENT_ALIGNMENT_FAILURE,
            "No plausible document boundary matched the template geometry.",
        )
    score, aspect, w, h, best = max(ranked, key=lambda item: item[0])
    if score < settings.min_score:
        raise DocumentError(
            ErrorCode.DOCUMENT_ALIGNMENT_FAILURE,
            "Document boundary quality is below the configured alignment threshold.",
        )
    destination = np.float32(
        [[0, 0], [ref_width - 1, 0], [ref_width - 1, ref_height - 1], [0, ref_height - 1]]
    )
    matrix = cv2.getPerspectiveTransform(best.points, destination)
    if not np.all(np.isfinite(matrix)) or abs(float(np.linalg.det(matrix))) < 1e-12:
        raise DocumentError(
            ErrorCode.DOCUMENT_ALIGNMENT_FAILURE, "Perspective transform is invalid."
        )
    aligned = cv2.warpPerspective(image, matrix, (ref_width, ref_height))
    return Alignment(aligned, round(float(score), 4), aspect, w, h)


def align_skip(
    image: np.ndarray, ref_width: int, ref_height: int, settings: AlignmentSettings
) -> Alignment:
    height, width = image.shape[:2]
    aspect = _aspect_score(width / height, ref_width / ref_height, settings.aspect_tolerance)
    if aspect <= 0:
        raise DocumentError(
            ErrorCode.TEMPLATE_INCOMPATIBLE,
            "Image aspect ratio is incompatible with the selected template; a whole page is not a document crop.",
        )
    resized = cv2.resize(
        image,
        (ref_width, ref_height),
        interpolation=cv2.INTER_AREA if width > ref_width else cv2.INTER_CUBIC,
    )
    return Alignment(resized, None, aspect, float(width), float(height))
