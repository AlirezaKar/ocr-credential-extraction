"""Quality gate (spec §6.3). Returns metrics + hard-fail codes; never raises."""
from __future__ import annotations
import cv2, numpy as np
from ..config import thresholds


def assess_quality(card_img: np.ndarray, coverage: float | None = None) -> dict:
    th = thresholds()["quality"]
    gray = cv2.cvtColor(card_img, cv2.COLOR_BGR2GRAY)
    H, W = gray.shape[:2]
    blur_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())

    hsv = cv2.cvtColor(card_img, cv2.COLOR_BGR2HSV)
    v = hsv[:, :, 2]
    glare = float((v > 250).mean())
    mean_l = float(gray.mean())

    metrics = {
        "short_side_px": int(min(H, W)),
        "blur_var": round(blur_var, 2),
        "glare_ratio": round(glare, 4),
        "exposure_mean_l": round(mean_l, 2),
        "coverage": None if coverage is None else round(coverage, 3),
    }
    fails, warns = [], []
    if metrics["short_side_px"] < th["min_short_side_px"]:
        fails.append("E_QUALITY_LOW_RES")
    elif metrics["short_side_px"] < th["warn_short_side_px"]:
        warns.append(("W_QUALITY", "resolution_below_preferred"))
    if blur_var < th["min_blur_var"]:
        fails.append("E_QUALITY_BLUR")
    elif blur_var < th["warn_blur_var"]:
        warns.append(("W_QUALITY", "blur_below_preferred"))
    if glare > th["max_glare_ratio"]:
        fails.append("E_QUALITY_GLARE")
    elif glare > th["warn_glare_ratio"]:
        warns.append(("W_QUALITY", "glare_above_preferred"))
    if not (th["min_exposure_mean_l"] <= mean_l <= th["max_exposure_mean_l"]):
        fails.append("E_QUALITY_EXPOSURE")
    if coverage is not None:
        if coverage < th["min_coverage"]:
            fails.append("E_QUALITY_COVERAGE")
        elif coverage < th["warn_coverage"]:
            warns.append(("W_QUALITY", "coverage_below_preferred"))

    return {"passed": not fails, "fail_codes": fails, "warnings": warns, "metrics": metrics}
