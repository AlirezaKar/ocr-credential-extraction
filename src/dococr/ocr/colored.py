"""Colour-isolated digit reading — the «شماره قرمز» case (spec §7.1.1 note).

Measured on the reference template (2026-11-26): the digits are dark maroon over a
brown ornament + blue guilloche and only ~10 px tall at 180 DPI. Multiple mask
strategies were evaluated (HSV red bands, hue+chroma, adaptive redness):

    strategy                    glyph comps   digits recovered
    HSV mask (0-13 / 166-180)        5           0
    hue + chroma conjunction         5           0
    adaptive percentile (p90)        2           0
    **redness R-(G+B)/2 > 22**       8           "852" of ~8, score 0.80

=> The field is NOT reliably recoverable at this resolution. The contract is:
return digits ONLY when the count matches the design's expected length; otherwise
return None and keep the diagnostics. Padding a partial read would silently corrupt
a database, so it is forbidden.
"""
from __future__ import annotations
import cv2, numpy as np
from ..normalize.numbers import fa_to_ascii_digits, only_digits

DEFAULT_EXPECTED = (8, 10)


def red_mask(img_bgr: np.ndarray, threshold: int = 22) -> np.ndarray:
    """Redness = R - (G+B)/2; separates crimson print from gold/brown ornament."""
    b, g, r = cv2.split(img_bgr.astype(np.int16))
    redness = r - (g + b) / 2.0
    m = np.uint8(redness > threshold) * 255
    return cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))


def glyph_components(mask: np.ndarray, min_h_ratio: float = 0.20,
                     max_h_ratio: float = 0.98) -> list[tuple[int, int, int, int]]:
    H = mask.shape[0]
    n, _lab, stats, _c = cv2.connectedComponentsWithStats(mask, 8)
    out = []
    for x, y, w, h, a in stats[1:]:
        if not (min_h_ratio * H <= h <= max_h_ratio * H):
            continue
        if w < 2 or w > 0.5 * mask.shape[1] or a < 0.10 * w * h:
            continue
        out.append((int(x), int(y), int(w), int(h)))
    return sorted(out, key=lambda b: b[0])


def strip(img_bgr: np.ndarray, mask: np.ndarray, keep_source_pixels: bool = True) -> np.ndarray:
    """White-background strip containing only the masked glyphs."""
    keep = np.zeros_like(mask)
    for x, y, w, h in glyph_components(mask):
        keep[y:y + h, x:x + w] = mask[y:y + h, x:x + w]
    if keep_source_pixels:
        gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
        out = np.full_like(gray, 255)
        out[keep > 0] = gray[keep > 0]
        out = cv2.normalize(out, None, 0, 255, cv2.NORM_MINMAX)
    else:
        out = cv2.bitwise_not(keep)
    out = cv2.cvtColor(out, cv2.COLOR_GRAY2BGR)
    return cv2.copyMakeBorder(out, 40, 40, 40, 40, cv2.BORDER_CONSTANT, value=(255, 255, 255))


def extract(crop_bgr: np.ndarray, read_fn, expected: tuple[int, int] = DEFAULT_EXPECTED,
            min_score: float = 0.45, scales: tuple[float, ...] = (6.0, 8.0, 5.0)) -> dict:
    """Try each scale; accept only a digit count inside `expected` with adequate score."""
    attempts = []
    best = {"digits": None, "score": 0.0, "scale": None, "n_components": 0}
    for scale in scales:
        up = cv2.resize(crop_bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        mask = red_mask(up)
        comps = glyph_components(mask)
        st = strip(up, mask, keep_source_pixels=True)
        nodes = read_fn(st)
        digits = only_digits(fa_to_ascii_digits(" ".join(n.text for n in nodes))) if nodes else ""
        score = float(max((n.score for n in nodes), default=0.0))
        attempts.append({"scale": scale, "n_components": len(comps),
                         "digits": digits or None, "score": round(score, 3)})
        if digits and expected[0] <= len(digits) <= expected[1] and score >= min_score:
            return {"digits": digits, "score": score, "scale": scale,
                    "n_components": len(comps), "attempts": attempts, "accepted": True}
        if len(digits) > len(best["digits"] or ""):
            best = {"digits": digits or None, "score": score, "scale": scale,
                    "n_components": len(comps)}
    best.update({"attempts": attempts, "accepted": False})
    # keep the partial read for diagnostics only — never as a value
    best["partial_digits"] = best.pop("digits")
    return best
