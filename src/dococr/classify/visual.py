"""Visual evidence (spec §8.1A): no ML training, Pillow/OpenCV only."""
from __future__ import annotations
import cv2, numpy as np
from ..config import thresholds

_CASCADE = None


def _face_cascade():
    global _CASCADE
    if _CASCADE is None:
        _CASCADE = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    return _CASCADE


def detect_portrait(card_img: np.ndarray) -> dict:
    """Portrait presence + normalised box. Drives the front/back decision for national_id."""
    th = thresholds()["portrait"]
    H, W = card_img.shape[:2]
    gray = cv2.cvtColor(card_img, cv2.COLOR_BGR2GRAY)
    gray = cv2.equalizeHist(gray)
    faces = _face_cascade().detectMultiScale(
        gray, scaleFactor=th["haar_scale_factor"],
        minNeighbors=th["haar_min_neighbors"],
        minSize=(max(24, int(W * th["min_rel_width"] * 0.8)),) * 2)
    cands = []
    for (x, y, w, h) in (faces if len(faces) else []):
        if w / W < th["min_rel_width"]:
            continue
        cands.append({"rel_bbox": [round(x / W, 4), round(y / H, 4), round(w / W, 4), round(h / H, 4)],
                      "rel_area": round((w * h) / (W * H), 4),
                      "side": "left" if (x + w / 2) < W / 2 else "right"})
    cands.sort(key=lambda c: -c["rel_area"])
    return {"present": bool(cands), "boxes": cands[:2],
            "best": cands[0] if cands else None}


def barcode_presence(card_img: np.ndarray) -> dict:
    """1D barcode detect + decode attempt (spec §7.1.2 field 4)."""
    out = {"present": False, "text": None}
    try:
        det = cv2.barcode.BarcodeDetector()
        ok, info, _types, _pts = det.detectAndDecodeWithType(card_img)
        if ok and info:
            return {"present": True, "text": str(info[0]) if isinstance(info, (list, tuple)) else str(info)}
        gray = cv2.cvtColor(card_img, cv2.COLOR_BGR2GRAY)
        gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
        col = np.abs(gx).mean(axis=0)
        col = col / (col.max() or 1)
        runs = (col > 0.35).astype(np.uint8)
        out["present"] = bool(runs.mean() > 0.12 and runs.sum() > 20)
    except Exception:
        pass
    return out


def visual_features(card_img: np.ndarray) -> dict:
    H, W = card_img.shape[:2]
    hsv = cv2.cvtColor(card_img, cv2.COLOR_BGR2HSV)
    mean_hsv = [round(float(x), 1) for x in hsv.reshape(-1, 3).mean(axis=0)]
    sat = float(hsv[:, :, 1].mean())
    return {
        "width": W, "height": H, "aspect": round(W / H, 4) if H else 0,
        "mean_hsv": mean_hsv, "mean_saturation": round(sat, 2),
        "portrait": detect_portrait(card_img),
        "barcode": barcode_presence(card_img),
        # a visible chip is a strong "new design" signal on smart cards
        "chip_like": _chip_like(card_img),
    }


def _chip_like(card_img: np.ndarray) -> bool:
    """Gold/silver rectangle of roughly chip size on the right half."""
    H, W = card_img.shape[:2]
    hsv = cv2.cvtColor(card_img, cv2.COLOR_BGR2HSV)
    gold = cv2.inRange(hsv, (15, 60, 120), (40, 255, 255))
    if (gold > 0).mean() < 0.002:
        return False
    cnts, _ = cv2.findContours(gold, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for c in cnts:
        x, y, w, h = cv2.boundingRect(c)
        if 0.06 * W <= w <= 0.16 * W and 0.10 * H <= h <= 0.30 * H:
            area_ratio = w * h / (W * H)
            if area_ratio > 0.006 and cv2.contourArea(c) / (w * h) > 0.55:
                return True
    return False
