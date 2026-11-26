"""Textual evidence (spec §8.1B): lexicon + pattern hits over OCR nodes."""
from __future__ import annotations
import difflib, re
from ..config import lexicon, thresholds
from ..ocr.regions import flatten_text
from ..normalize.names import normalize_fa_text

MRZ_RE = re.compile(r"^[A-Z0-9<]{28,44}$")
PLATE_RE = re.compile(r"[0-9]{2}\s*[^\s]{1,3}\s*[0-9]{3}")
_POSTAL = re.compile(r"[0-9]{5}-?[0-9]{5}")


def _hit(needle: str, hay: str, ratio: float) -> float:
    n = normalize_fa_text(needle).lower()
    h = normalize_fa_text(hay).lower()
    if not n:
        return 0.0
    if n in h:
        return 1.0
    for tok in h.split("|"):
        tok = tok.strip()
        if not tok:
            continue
        if difflib.SequenceMatcher(None, n, tok).ratio() >= ratio or \
           difflib.SequenceMatcher(None, n, tok).find_longest_match(0, len(n), 0, len(tok)).size >= max(4, len(n) * 0.7):
            return 0.85
    return 0.0


def textual_features(nodes, doc_family: str | None = None) -> dict:
    lex = lexicon()
    ratio = thresholds()["classification"]["label_fuzzy_ratio"]
    text = flatten_text(nodes)
    scores, evidence = {}, []
    for doc_type, entry in lex.items():
        s = 0.0
        for kind, w in (("strong", 1.0), ("back_strong", 0.9), ("weak", 0.35)):
            for needle in entry.get(kind, []):
                hit = _hit(needle, text, ratio)
                if hit:
                    s += hit * w
                    evidence.append({"signal": f"text.{doc_type}.{kind}", "value": needle,
                                     "vote": doc_type, "weight": round(hit * w, 3)})
        scores[doc_type] = round(min(1.0, s / 2.5), 3)

    patterns = {
        "mrz_2_lines": sum(1 for n in nodes if MRZ_RE.match(n.text.strip().upper())) >= 2,
        "plate_like": bool(PLATE_RE.search(text)),
        "postal_like": bool(_POSTAL.search(text.replace(" ", ""))),
        "digit_run_14plus": bool(re.search(r"[0-9]{14,}", text.replace("-", "").replace(" ", ""))),
    }
    if patterns["mrz_2_lines"]:
        scores["passport"] = round(max(scores.get("passport", 0), 0.9), 3)
        evidence.append({"signal": "pattern.mrz", "value": True, "vote": "passport", "weight": 0.9})
    if patterns["plate_like"]:
        for t in ("vehicle_registration_card", "vehicle_title_deed"):
            scores[t] = round(max(scores.get(t, 0), 0.5), 3)
        evidence.append({"signal": "pattern.plate", "value": True,
                         "vote": "vehicle_*", "weight": 0.5})
    return {"scores": scores, "evidence": evidence, "patterns": patterns, "text": text}


def design_scores(nodes, doc_type: str, visual: dict) -> tuple[dict, list[dict]]:
    """Design-generation evidence, conditional on the chosen type (spec §8.2)."""
    lex = lexicon().get(doc_type, {})
    ratio = thresholds()["classification"]["label_fuzzy_ratio"]
    text = flatten_text(nodes)
    out, ev = {}, []
    for design, needles in (lex.get("design") or {}).items():
        s = 0.0
        for needle in needles:
            hit = _hit(needle, text, ratio)
            if hit:
                s += hit
                ev.append({"signal": f"text.design.{design}", "value": needle,
                           "vote": f"{doc_type}:{design}", "weight": round(hit, 3)})
        out[design] = min(1.0, s)

    if doc_type == "national_id":
        p = visual["portrait"]
        if p["present"]:
            side = p["best"]["side"]
            vote = "old" if side == "left" else "new"
            out[vote] = round(out.get(vote, 0) + 0.55, 3)
            ev.append({"signal": "visual.portrait_side", "value": side,
                       "vote": f"national_id:{vote}", "weight": 0.55})
        if visual.get("chip_like"):
            out["new"] = round(out.get("new", 0) + 0.6, 3)
            ev.append({"signal": "visual.chip", "value": True,
                       "vote": "national_id:new", "weight": 0.6})
    return out, ev


def face_scores(nodes, doc_type: str, visual: dict) -> tuple[dict, list[dict]]:
    lex = lexicon().get(doc_type, {})
    ratio = thresholds()["classification"]["label_fuzzy_ratio"]
    text = flatten_text(nodes)
    out, ev = {}, []
    for face, needles in (lex.get("face") or {}).items():
        s = 0.0
        for needle in needles:
            hit = _hit(needle, text, ratio)
            if hit:
                s += hit
                ev.append({"signal": f"text.face.{face}", "value": needle,
                           "vote": f"{doc_type}:{face}", "weight": round(hit, 3)})
        out[face] = min(1.0, s / 1.6)

    p = visual["portrait"]
    if doc_type == "national_id":
        if p["present"]:
            out["front"] = round(min(1.0, out.get("front", 0) + 0.95), 3)
            ev.append({"signal": "visual.portrait_present", "value": True,
                       "vote": "national_id:front", "weight": 0.95})
        else:
            out["back"] = round(min(1.0, out.get("back", 0) + 0.55), 3)
            ev.append({"signal": "visual.portrait_absent", "value": True,
                       "vote": "national_id:back", "weight": 0.55})
    return out, ev
