"""Perspective warp + deskew to the canonical frame (spec §6.2 steps 2-5)."""
from __future__ import annotations
import cv2, numpy as np
from ..config import canonical_width


def warp_card(img: np.ndarray, quad: np.ndarray, doc_type: str | None = None,
              aspect_override: float | None = None) -> np.ndarray:
    q = np.asarray(quad, np.float32)
    w = float(np.linalg.norm(q[1] - q[0]))
    h = float(np.linalg.norm(q[3] - q[0]))
    aspect = aspect_override or (w / h if h else 1.55)
    out_w = canonical_width(doc_type)
    out_h = max(1, int(round(out_w / aspect)))
    dst = np.array([[0, 0], [out_w - 1, 0], [out_w - 1, out_h - 1], [0, out_h - 1]], np.float32)
    M = cv2.getPerspectiveTransform(q, dst)
    return cv2.warpPerspective(img, M, (out_w, out_h), flags=cv2.INTER_CUBIC,
                              borderMode=cv2.BORDER_REPLICATE)


def deskew(img: np.ndarray, max_angle: float = 15.0) -> tuple[np.ndarray, float]:
    """Fine rotation estimate from near-horizontal text/inner lines."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 50, 150)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=80,
                            minLineLength=int(gray.shape[1] * 0.25), maxLineGap=8)
    if lines is None:
        return img, 0.0
    angles = []
    for x1, y1, x2, y2 in lines[:, 0]:
        a = np.degrees(np.arctan2(y2 - y1, x2 - x1))
        if abs(a) <= max_angle:
            angles.append(a)
    if not angles:
        return img, 0.0
    angle = float(np.median(angles))
    if abs(angle) < 0.15:
        return img, 0.0
    h, w = img.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    out = cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_CUBIC,
                         borderMode=cv2.BORDER_REPLICATE)
    return out, round(angle, 2)


def orient_upright(img: np.ndarray, quad_aspect: float) -> tuple[np.ndarray, int]:
    """Landscape cards are upright in this domain; portrait quads are rotated 90°."""
    if quad_aspect >= 1.0:
        return img, 0
    return cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE), 90
