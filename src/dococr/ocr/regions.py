"""Label->value pairing and pattern search (spec §9 `ocr/regions.py`).

Strategy order for every field:
  1. label node  -> nearest value node to its LEFT (this domain is RTL)
  2. inline anchors (value printed inside a sentence)
  3. relative ROI + regex
  4. page-level regex scan
"""
from __future__ import annotations
import difflib, re
import numpy as np
from .engine import OcrNode
from ..config import thresholds
from ..normalize.names import normalize_fa_text, clean_value_edges
from ..normalize.numbers import fa_to_ascii_digits


def _ratio(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a, b).ratio()


def find_label(nodes: list[OcrNode], labels: list[str], fuzzy: float | None = None,
               y_range: tuple[float, float] | None = None) -> tuple[OcrNode | None, float, str]:
    """Exact match wins over containment, containment over fuzzy ratio.

    Exact-first is what disambiguates «نام» from «نام خانوادگی» / «نام پدر».
    """
    fuzzy = fuzzy if fuzzy is not None else thresholds()["classification"]["label_fuzzy_ratio"]
    cands = [n for n in nodes if not y_range or (y_range[0] <= n.cy <= y_range[1])]
    best: tuple[OcrNode | None, float, str] = (None, 0.0, "")
    for lab in labels:
        lab_n = normalize_fa_text(lab)
        for n in cands:
            t = clean_value_edges(n.text)
            if not t:
                continue
            if t == lab_n:
                return n, 1.0, "exact"
            score, kind = 0.0, ""
            if lab_n and lab_n in t:
                score, kind = 0.92 + 0.08 * (len(lab_n) / max(1, len(t))), "contains"
            else:
                r = _ratio(lab_n, t)
                if r >= fuzzy:
                    score, kind = r, "fuzzy"
            if score > best[1]:
                best = (n, score, kind)
    return best


def value_left_of(label: OcrNode, nodes: list[OcrNode], exclude: list[OcrNode] | None = None,
                  exclude_norms: set[str] | None = None, row_tol: float = 0.75,
                  max_dx: float | None = None) -> OcrNode | None:
    """Nearest text node to the LEFT of `label` on the same baseline."""
    ex_ids = {id(e) for e in (exclude or [])}
    best, best_dx = None, float("inf")
    for n in nodes:
        if id(n) in ex_ids or n is label:
            continue
        if exclude_norms and n.norm in exclude_norms:
            continue
        if abs(n.cy - label.cy) > row_tol * max(label.h, n.h):
            continue
        if n.x2 > label.x1 + 0.35 * label.w:      # must be to the left, allow slight overlap
            continue
        dx = label.x1 - n.x2
        if max_dx is not None and dx > max_dx:
            continue
        if dx < best_dx:
            best, best_dx = n, dx
    return best


def value_right_of(label: OcrNode, nodes: list[OcrNode], row_tol: float = 0.75) -> OcrNode | None:
    best, best_dx = None, float("inf")
    for n in nodes:
        if abs(n.cy - label.cy) > row_tol * max(label.h, n.h):
            continue
        if n.x1 < label.x2 - 0.35 * label.w:
            continue
        dx = n.x1 - label.x2
        if dx < best_dx:
            best, best_dx = n, dx
    return best


def value_below(label: OcrNode, nodes: list[OcrNode], x_tol: float = 1.2) -> OcrNode | None:
    best, best_dy = None, float("inf")
    for n in nodes:
        if n.y1 < label.y2:
            continue
        if abs(n.cx - label.cx) > x_tol * max(label.w, n.w):
            continue
        dy = n.y1 - label.y2
        if dy < best_dy:
            best, best_dy = n, dy
    return best


def find_inline(nodes: list[OcrNode], right_anchor: str, left_anchor: str) -> OcrNode | None:
    """Value printed between two sentence fragments: «این کارت تا تاریخ» [VALUE] «اعتبار دارد»."""
    r, rs, _ = find_label(nodes, [right_anchor])
    l, ls, _ = find_label(nodes, [left_anchor])
    if r and l:
        lo, hi = min(r.x1, l.x1) - 2, max(r.x1, l.x1)
        cands = [n for n in nodes if n is not r and n is not l
                 and lo <= n.cx <= hi
                 and abs(n.cy - (r.cy + l.cy) / 2) < 0.9 * max(r.h, l.h, n.h)]
        if cands:
            return min(cands, key=lambda n: abs(n.cx - (r.x1 + l.x2) / 2))
    if r:   # left fragment missing -> nearest node to the left of the right anchor
        return value_left_of(r, nodes)
    return None


def find_by_regex(nodes: list[OcrNode], pattern: str | re.Pattern,
                  roi: tuple[float, float, float, float] | None = None) -> OcrNode | None:
    rx = re.compile(pattern) if isinstance(pattern, str) else pattern
    cands = []
    for n in nodes:
        if roi:
            x, y, w, h = n.rel
            cx, cy = x + w / 2, y + h / 2
            if not (roi[0] <= cx <= roi[2] and roi[1] <= cy <= roi[3]):
                continue
        # digits must be ASCII-normalised before regex matching (spec §7.7 rule 1):
        # OCR returns ۰-۹ / ٠-٩, so an ASCII pattern would never match raw text.
        if rx.search(n.text) or rx.search(n.norm) or rx.search(fa_to_ascii_digits(n.text)):
            cands.append(n)
    if not cands:
        return None
    return max(cands, key=lambda n: (n.score, -len(n.text)))


def flatten_text(nodes: list[OcrNode]) -> str:
    return " | ".join(n.norm for n in sorted(nodes, key=lambda n: (n.cy, -n.cx)))
