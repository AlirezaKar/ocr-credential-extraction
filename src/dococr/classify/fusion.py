"""Fusion + decision (spec §8.2). Every decision is explainable via `evidence`."""
from __future__ import annotations
from ..config import thresholds
from .textual import textual_features, design_scores, face_scores
from .labels import TYPE_FA


def _clamp(scores: dict) -> dict:
    return {k: round(min(1.0, max(0.0, float(v))), 3) for k, v in scores.items()}


def _decide(scores: dict, min_score: float, min_margin: float) -> tuple[str | None, float, float]:
    ranked = sorted(((k, v) for k, v in scores.items() if v > 0), key=lambda kv: -kv[1])
    if not ranked:
        return None, 0.0, 0.0
    top, top_s = ranked[0]
    second_s = ranked[1][1] if len(ranked) > 1 else 0.0
    if top_s < min_score or (top_s - second_s) < min_margin:
        return None, top_s, top_s - second_s
    return top, top_s, top_s - second_s


def classify_card(nodes, visual: dict) -> dict:
    th = thresholds()["classification"]
    txt = textual_features(nodes)
    scores = dict(txt["scores"])
    evidence = list(txt["evidence"])

    # aspect-ratio prior: card-like frames only reinforce card-ish types
    if 1.35 <= visual["aspect"] <= 1.75:
        for t in ("national_id", "vehicle_registration_card", "military_service_card"):
            if scores.get(t, 0) > 0:
                scores[t] = round(min(1.0, scores[t] + 0.10), 3)
                evidence.append({"signal": "visual.aspect", "value": visual["aspect"],
                                 "vote": t, "weight": 0.10})

    scores = _clamp(scores)
    doc_type, conf_t, margin = _decide(scores, th["min_score"], th["min_margin"])
    out = {"type": doc_type, "type_fa": TYPE_FA.get(doc_type) if doc_type else None,
           "type_scores": scores, "type_margin": round(margin, 3),
           "design": None, "face": None, "confidence": {"type": round(conf_t, 3),
                                                       "design": None, "face": None},
           "evidence": evidence, "method": "hybrid_visual_textual", "forced": False}

    if not doc_type:
        return out

    d_scores, d_ev = design_scores(nodes, doc_type, visual)
    d_scores = _clamp(d_scores)
    design, conf_d, _ = _decide(d_scores, th["min_score"] * 0.9, th["min_margin"] * 0.6)
    evidence.extend(d_ev)

    f_scores, f_ev = face_scores(nodes, doc_type, visual)
    f_scores = _clamp(f_scores)
    face, conf_f, _ = _decide(f_scores, th["min_score"] * 0.9, th["min_margin"] * 0.6)
    evidence.extend(f_ev)

    out.update({"design": design, "face": face,
                "design_scores": {k: round(v, 3) for k, v in d_scores.items()},
                "face_scores": {k: round(v, 3) for k, v in f_scores.items()},
                "confidence": {"type": round(conf_t, 3), "design": round(conf_d, 3),
                               "face": round(conf_f, 3)}})
    return out
