"""Conservative auto-identification: geometry alone can never select a template."""

import math
from dataclasses import dataclass

import cv2
import numpy as np

from document_ocr.config import AlignmentSettings
from document_ocr.errors import DocumentError, ErrorCode
from document_ocr.imaging.alignment import Alignment, align_detect, align_skip, find_candidates
from document_ocr.templates.registry import RegisteredTemplate, TemplateRegistry


@dataclass
class TemplateMatch:
    template: RegisteredTemplate
    alignment: Alignment
    score: float


def _orb_score(
    reference: np.ndarray, candidate: np.ndarray, minimum_matches: int, minimum_inliers: int
) -> float:
    orb = cv2.ORB_create(nfeatures=1800)
    ref_gray = cv2.cvtColor(reference, cv2.COLOR_BGR2GRAY)
    candidate_gray = cv2.cvtColor(candidate, cv2.COLOR_BGR2GRAY)
    kp1, des1 = orb.detectAndCompute(ref_gray, None)
    kp2, des2 = orb.detectAndCompute(candidate_gray, None)
    if des1 is None or des2 is None or len(des1) < 2 or len(des2) < 2:
        return 0.0
    pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(des1, des2, k=2)
    good = [
        pair[0] for pair in pairs if len(pair) == 2 and pair[0].distance < 0.75 * pair[1].distance
    ]
    if len(good) < minimum_matches:
        return 0.0
    source = np.float32([kp1[item.queryIdx].pt for item in good]).reshape(-1, 1, 2)
    target = np.float32([kp2[item.trainIdx].pt for item in good]).reshape(-1, 1, 2)
    matrix, mask = cv2.findHomography(source, target, cv2.RANSAC, 5.0)
    if matrix is None or mask is None or not np.isfinite(matrix).all():
        return 0.0
    inliers = int(mask.sum())
    fraction = inliers / len(good)
    if inliers < minimum_inliers or fraction < 0.45:
        return 0.0
    # A homography must roughly agree with the already rectified coordinate system;
    # a matching logo in a very different location is not enough.
    h, w = ref_gray.shape
    corners = np.float32([[[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]]])
    projected = cv2.perspectiveTransform(corners, matrix)[0]
    if (
        not np.isfinite(projected).all()
        or np.max(np.linalg.norm(projected - corners[0], axis=1)) > max(w, h) * 0.35
    ):
        return 0.0
    return min(1.0, 0.65 * min(inliers / 20, 1.0) + 0.35 * fraction)


def _anchor_scores(
    reference: np.ndarray, candidate: np.ndarray, template: RegisteredTemplate
) -> list[float]:
    ref = cv2.cvtColor(reference, cv2.COLOR_BGR2GRAY)
    target = cv2.cvtColor(candidate, cv2.COLOR_BGR2GRAY)
    h, w = ref.shape
    scores = []
    for anchor in template.config.matching.anchors:
        x1, y1, x2, y2 = anchor.roi
        patch = ref[y1:y2, x1:x2]
        padding = max(4, round(max(x2 - x1, y2 - y1) * 0.04))
        search = target[
            max(0, y1 - padding) : min(h, y2 + padding), max(0, x1 - padding) : min(w, x2 + padding)
        ]
        if (
            search.shape[0] < patch.shape[0]
            or search.shape[1] < patch.shape[1]
            or float(search.std()) < 5
        ):
            scores.append(0.0)
            continue
        comparison = cv2.matchTemplate(search, patch, cv2.TM_CCOEFF_NORMED)
        score = float(np.max(comparison))
        scores.append(max(0.0, min(1.0, score)) if math.isfinite(score) else 0.0)
    return scores


def visual_score(template: RegisteredTemplate, alignment: Alignment) -> float:
    reference = template.reference
    if reference is None:
        return 0.0
    settings = template.config.matching
    orb = _orb_score(reference, alignment.image, settings.min_feature_matches, settings.min_inliers)
    anchors = _anchor_scores(reference, alignment.image, template)
    if any(score < anchor.min_correlation for score, anchor in zip(anchors, settings.anchors)):
        return 0.0
    if anchors:
        anchor_score = sum(anchors) / len(anchors)
        if orb > 0:
            return 0.65 * orb + 0.35 * anchor_score
        # With no ORB support, a single common label/logo is too weak.
        return 0.9 * anchor_score if len(anchors) >= 2 else 0.0
    return orb


def identify_template(
    image: np.ndarray, kind: str, registry: TemplateRegistry, mode: str, settings: AlignmentSettings
) -> TemplateMatch:
    available = [
        entry
        for entry in registry.list()
        if entry.reference is not None and kind in entry.config.allowed_inputs
    ]
    if not available:
        raise DocumentError(
            ErrorCode.UNKNOWN_TEMPLATE,
            "No compatible template has a reference image for automatic identification.",
        )
    candidates = find_candidates(image, settings) if mode == "detect" else None
    if mode == "detect" and not candidates:
        raise DocumentError(
            ErrorCode.DOCUMENT_ALIGNMENT_FAILURE, "No plausible document boundary was detected."
        )
    matches = []
    aligned_any = False
    for entry in available:
        config = entry.config
        try:
            alignment = (
                align_detect(
                    image, config.reference_width, config.reference_height, settings, candidates
                )
                if mode == "detect"
                else align_skip(image, config.reference_width, config.reference_height, settings)
            )
        except DocumentError:
            continue
        aligned_any = True
        visual = visual_score(entry, alignment)
        # Even a misconfigured zero threshold must not permit geometry-only selection.
        if visual <= 0 or visual < config.matching.min_visual_score:
            continue
        score = 0.2 * alignment.aspect_score + 0.8 * visual
        matches.append(TemplateMatch(entry, alignment, round(float(score), 4)))
    if not aligned_any and mode == "detect":
        raise DocumentError(
            ErrorCode.DOCUMENT_ALIGNMENT_FAILURE,
            "No detected boundary was compatible with a known template.",
        )
    if not matches:
        raise DocumentError(
            ErrorCode.UNKNOWN_TEMPLATE,
            "Visual evidence is insufficient to identify a known template.",
        )
    matches.sort(key=lambda item: item.score, reverse=True)
    best = matches[0]
    if best.score < best.template.config.matching.min_score:
        raise DocumentError(
            ErrorCode.UNKNOWN_TEMPLATE, "No template met its identification threshold."
        )
    if len(matches) > 1:
        margin = max(
            best.template.config.matching.ambiguity_margin,
            matches[1].template.config.matching.ambiguity_margin,
        )
        if best.score - matches[1].score <= margin:
            raise DocumentError(
                ErrorCode.AMBIGUOUS_TEMPLATE,
                "More than one template has similar identification evidence.",
            )
    return best
