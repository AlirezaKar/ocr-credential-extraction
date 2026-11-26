"""Enhancement + ROI helpers (spec §6.2 step 6)."""
from __future__ import annotations
import cv2, numpy as np


def enhance(img: np.ndarray, clahe: bool = False, unsharp: bool = False) -> np.ndarray:
    """Default = edge-preserving bilateral denoise ONLY.

    Measured on the first real template (spec §9.2): CLAHE + unsharp amplify the
    guilloche background pattern of security printing and cut OCR detections from
    14 nodes / 6-of-6 labels down to 6 nodes / 1-of-6. They stay available behind
    flags for genuinely low-contrast scans, but are OFF by default.
    """
    out = cv2.bilateralFilter(img, 7, 45, 45)
    if clahe:
        lab = cv2.cvtColor(out, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        l = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(l)
        out = cv2.cvtColor(cv2.merge([l, a, b]), cv2.COLOR_LAB2BGR)
    if unsharp:
        blur = cv2.GaussianBlur(out, (0, 0), 1.2)
        out = cv2.addWeighted(out, 1.35, blur, -0.35, 0)
    return out


def binarize(img: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                 cv2.THRESH_BINARY, 31, 12)


def crop_rel(img: np.ndarray, roi: list[float], pad: float = 0.0) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    H, W = img.shape[:2]
    x1 = int((roi[0] - pad) * W); y1 = int((roi[1] - pad) * H)
    x2 = int((roi[2] + pad) * W); y2 = int((roi[3] + pad) * H)
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(W, max(x2, x1 + 2)), min(H, max(y2, y1 + 2))
    return img[y1:y2, x1:x2].copy(), (x1, y1, x2 - x1, y2 - y1)


def upscale(img: np.ndarray, factor: float) -> np.ndarray:
    if factor == 1.0:
        return img
    interp = cv2.INTER_CUBIC if factor > 1 else cv2.INTER_AREA
    return cv2.resize(img, None, fx=factor, fy=factor, interpolation=interp)
