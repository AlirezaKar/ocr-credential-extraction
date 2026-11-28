"""Document detection: N card quads per image (spec §4.1, §6.2 step 1)."""
from __future__ import annotations
from dataclasses import dataclass
import cv2, numpy as np
from ..config import thresholds


@dataclass
class CardRegion:
    quad: np.ndarray          # (4,2) float32, TL,TR,BR,BL
    bbox: tuple[int, int, int, int]
    area_ratio: float
    index: int = 0

    @property
    def aspect(self) -> float:
        w = np.linalg.norm(self.quad[1] - self.quad[0])
        h = np.linalg.norm(self.quad[3] - self.quad[0])
        return float(w / h) if h else 0.0

    @property
    def corners(self) -> list[list[float]]:
        return [[round(float(x), 1), round(float(y), 1)] for x, y in self.quad]


def order_quad(pts: np.ndarray) -> np.ndarray:
    """Order 4 points TL, TR, BR, BL."""
    pts = np.asarray(pts, dtype=np.float32).reshape(-1, 2)
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1).ravel()
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)],
                    pts[np.argmax(s)], pts[np.argmax(d)]], dtype=np.float32)


def _iou(a: tuple, b: tuple) -> float:
    ax, ay, aw, ah = a; bx, by, bw, bh = b
    x1, y1 = max(ax, bx), max(ay, by)
    x2, y2 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    union = aw * ah + bw * bh - inter
    return inter / union if union else 0.0


def _mask_non_paper(img: np.ndarray) -> np.ndarray:
    """Separate document bodies from the (near-white) surface they lie on."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    # paper level = median of a 6px frame border
    border = np.concatenate([gray[:6].ravel(), gray[-6:].ravel(),
                            gray[:, :6].ravel(), gray[:, -6:].ravel()])
    paper = float(np.median(border))
    thr = max(180.0, paper - 12.0)
    m = ((gray < thr) | (hsv[:, :, 1] > 28)).astype(np.uint8) * 255
    k = max(5, int(round(min(img.shape[:2]) * 0.012)) | 1)
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)))
    return m


def detect_cards(img: np.ndarray) -> list[CardRegion]:
    th = thresholds()["detect"]
    H, W = img.shape[:2]
    frame_area = float(H * W)
    mask = _mask_non_paper(img)
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    found: list[tuple[tuple, np.ndarray, float]] = []

    for c in sorted(cnts, key=cv2.contourArea, reverse=True):
        area = cv2.contourArea(c)
        if area < th["min_area_ratio"] * frame_area or area > th["max_area_ratio"] * frame_area:
            continue
        rect = cv2.minAreaRect(c)
        (cx, cy), (rw, rh), ang = rect
        if rw < 1 or rh < 1:
            continue
        if rw < rh:                      # normalise to landscape
            rw, rh = rh, rw
            ang += 90
        aspect = rw / rh
        if not (th["min_aspect"] <= aspect <= th["max_aspect"]):
            continue
        box = cv2.boxPoints(((cx, cy), (rw, rh), ang))
        # pad 3% so the laminate border is included
        pad_w, pad_h = rw * 0.03, rh * 0.03
        box = _expand_box(box, (cx, cy), pad_w, pad_h)
        quad = order_quad(box)
        quad[:, 0] = np.clip(quad[:, 0], 0, W - 1)
        quad[:, 1] = np.clip(quad[:, 1], 0, H - 1)
        x, y, w, h = cv2.boundingRect(quad.astype(np.int32))
        bbox = (int(x), int(y), int(w), int(h))
        if any(_iou(bbox, f[0]) > th["iou_dedup"] for f in found):
            continue
        found.append((bbox, quad, area / frame_area))

    if not found:
        aspect = max(W, H) / max(1, min(W, H))
        if th["min_aspect"] <= aspect <= th["max_aspect"]:
            quad = np.array([[0, 0], [W - 1, 0], [W - 1, H - 1], [0, H - 1]], dtype=np.float32)
            return [CardRegion(quad=quad, bbox=(0, 0, W, H), area_ratio=1.0, index=0)]

    found.sort(key=lambda f: (f[0][1] // max(1, H // 12), f[0][0]))
    return [CardRegion(quad=q, bbox=bb, area_ratio=ar, index=i)
            for i, (bb, q, ar) in enumerate(found)]


def _expand_box(box: np.ndarray, center: tuple[float, float], dw: float, dh: float) -> np.ndarray:
    out = box.copy().astype(np.float32)
    for i, (px, py) in enumerate(out):
        dx, dy = px - center[0], py - center[1]
        out[i] = (px + np.sign(dx) * dw / 2, py + np.sign(dy) * dh / 2)
    return out
