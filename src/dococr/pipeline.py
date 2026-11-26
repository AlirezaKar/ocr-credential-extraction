"""Orchestrator — the "main script" of spec §4 / Part 4.

image -> detect N sides -> per side: quality -> rectify/enhance -> classify -> extract -> validate
"""
from __future__ import annotations
import json, pathlib, time
from dataclasses import dataclass, field
import cv2, numpy as np

from . import envelope as env
from .config import field_maps
from .errors import DocError
from .io.loader import load_image
from .preprocess.detect import detect_cards
from .preprocess.rectify import warp_card, deskew
from .preprocess.enhance import enhance, binarize
from .preprocess.quality import assess_quality
from .ocr.engine import read_nodes
from .classify.visual import visual_features
from .classify.fusion import classify_card
from .classify.labels import TYPE_FA
from .extractors.base import ExtractionContext
from .extractors.registry import get_extractor, available
from .validate.rules import validate_fields


@dataclass
class Options:
    quality_gate: bool = True          # spec §6.3: terminal retake on failure
    force: str | None = None           # "type:design:face" -> bypass classification
    debug_dir: str | None = None
    enhance: bool = True
    deskew: bool = True
    ocr_min_score: float = 0.25


def process(src, options: Options | None = None) -> dict:
    opts = options or Options()
    t0 = time.perf_counter()
    img, meta = load_image(src)
    group_id = env.new_group_id()
    cards = detect_cards(img)
    timings = {"detect": round((time.perf_counter() - t0) * 1000)}

    if not cards:
        err = DocError("E_NO_DOCUMENT_FOUND", {"image": meta.to_dict()})
        return env.envelope(meta.to_dict(), [], status="needs_resubmission",
                            error=err.to_dict(), group_id=group_id, timings=timings)

    results, warnings = [], []
    single = len(cards) == 1
    for card in cards:
        t_card = time.perf_counter()
        res = _process_card(img, card, opts, group_id, single)
        res["timing_ms"] = round((time.perf_counter() - t_card) * 1000)
        results.append(res)
        warnings.extend(w.get("code") for w in res.get("warnings", []))

    _link_pairs(results, group_id)
    timings["total"] = round((time.perf_counter() - t0) * 1000)
    status = "ok" if all(r["status"] == "ok" for r in results) else "partial"
    if results and all(r["status"] != "ok" for r in results):
        status = "needs_resubmission"
    return env.envelope(meta.to_dict(), results, status=status, group_id=group_id,
                        timings=timings, warnings=sorted({w for w in warnings if w}))


def _process_card(img: np.ndarray, card, opts: Options, group_id: str,
                  single_document: bool = True) -> dict:
    t0 = time.perf_counter()
    warnings: list[dict] = []

    # --- rectify (spec §6.2). Re-warp later at the type's canonical size.
    warped = warp_card(img, card.quad, None, aspect_override=card.aspect)
    if opts.deskew:
        warped, applied = deskew(warped)
    else:
        applied = 0.0
    frame = enhance(warped) if opts.enhance else warped

    # --- native resolution: measured on the ORIGINAL quad, not the upscaled frame
    w_native = float(np.linalg.norm(card.quad[1] - card.quad[0]))
    h_native = float(np.linalg.norm(card.quad[3] - card.quad[0]))
    native_short = int(min(w_native, h_native))
    # spec §6.3 coverage = document area / frame area -> only meaningful for a single document
    cov = card.area_ratio if single_document else None
    quality = assess_quality(frame, coverage=cov)
    quality["metrics"]["coverage"] = round(card.area_ratio, 3)
    quality["metrics"]["coverage_gated"] = single_document
    if native_short < quality["metrics"]["short_side_px"]:
        quality["metrics"]["short_side_px"] = native_short
        quality["metrics"]["short_side_native_px"] = native_short
        q = assess_quality(frame, coverage=cov)
        quality["fail_codes"] = q["fail_codes"]; quality["warnings"] = q["warnings"]
        quality["passed"] = not q["fail_codes"]

    base = {"index": card.index, "quad": card.corners, "bbox": card.bbox,
            "quality": quality, "rotation_applied": applied}

    if not quality["passed"] and opts.quality_gate:
        err = DocError(quality["fail_codes"][0],
                       {"metrics": quality["metrics"], "side": card.index})
        base.update({"status": "needs_resubmission", "error": err.to_dict(),
                     "document": None, "fields": None, "classification": None})
        return base
    if not quality["passed"]:
        warnings.append({"code": "W_QUALITY_GATED_OFF",
                         "detail": ",".join(quality["fail_codes"])})

    # --- visual + textual classification
    visual = visual_features(frame)
    nodes = read_nodes(frame, min_score=opts.ocr_min_score,
                       frame_size=(frame.shape[1], frame.shape[0]))

    if opts.force:
        parts = (opts.force.split(":") + [None, None, None])[:3]
        cls = {"type": parts[0], "design": parts[1], "face": parts[2],
               "type_fa": TYPE_FA.get(parts[0]), "forced": True,
               "confidence": {"type": 1.0, "design": 1.0, "face": 1.0},
               "evidence": [{"signal": "cli.force", "value": opts.force, "vote": opts.force,
                             "weight": 1.0}],
               "method": "forced"}
    else:
        cls = classify_card(nodes, visual)

    document = {"type": cls["type"], "type_fa": cls.get("type_fa"),
                "design": cls["design"], "face": cls["face"],
                "vehicle_category": None, "complete": None, "pair_id": None}

    if not cls["type"]:
        err = DocError("E_IDENTIFY_UNKNOWN", {"type_scores": cls.get("type_scores")})
        base.update({"status": "needs_resubmission", "error": err.to_dict(),
                     "document": document, "classification": cls, "fields": None,
                     "warnings": warnings})
        return base
    if not cls["design"] or not cls["face"]:
        err = DocError("E_IDENTIFY_LOW_CONFIDENCE",
                       {"design": cls["design"], "face": cls["face"]})
        base.update({"status": "needs_resubmission", "error": err.to_dict(),
                     "document": document, "classification": cls, "fields": None,
                     "warnings": warnings})
        return base

    extractor = get_extractor(cls["type"], cls["design"], cls["face"])
    if extractor is None:
        err = DocError("E_UNSUPPORTED_DESIGN",
                       {"combination": f"{cls['type']}:{cls['design']}:{cls['face']}",
                        "implemented": [":".join(a) for a in available()]})
        base.update({"status": "needs_resubmission", "error": err.to_dict(),
                     "document": document, "classification": cls, "fields": None,
                     "warnings": warnings})
        return base

    # --- extraction
    fm = field_maps().get(cls["type"], {}).get(cls["design"], {}).get(cls["face"], {})
    t_ocr = time.perf_counter()

    def read_roi(roi, pad=0.0, scale=1.0, base_nodes=None):
        H, W = frame.shape[:2]
        x1 = max(0, int((roi[0] - pad) * W)); y1 = max(0, int((roi[1] - pad) * H))
        x2 = min(W, int((roi[2] + pad) * W)); y2 = min(H, int((roi[3] + pad) * H))
        crop = frame[y1:y2, x1:x2]
        if scale != 1.0 and crop.size:
            crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        return read_nodes(crop, min_score=0.15, offset=(x1, y1),
                          frame_size=(W, H))

    ctx = ExtractionContext(img=frame, img_bin=binarize(frame), nodes=nodes,
                            doc_type=cls["type"], design=cls["design"], face=cls["face"],
                            field_map=fm, visual=visual, read_roi=read_roi,
                            debug_dir=opts.debug_dir, warnings=list(warnings))
    ext = extractor.extract(ctx)
    fields = ext.to_dict()          # canonical Persian form (§7.7 / config/output.yaml)
    report = validate_fields(fields, cls["type"], cls["face"])

    if opts.debug_dir:
        pathlib.Path(opts.debug_dir).mkdir(parents=True, exist_ok=True)
        stem = f"{opts.debug_dir}/side{card.index}"
        cv2.imwrite(f"{stem}_frame.png", frame)
        cv2.imwrite(f"{stem}_bin.png", ctx.img_bin)
        pathlib.Path(f"{stem}_ocr.json").write_text(
            json.dumps([n.to_source() for n in nodes], ensure_ascii=False, indent=2),
            encoding="utf-8")

    base.update({
        "status": "ok",
        "error": None,
        "document": document,
        "classification": {k: cls[k] for k in
                           ("type", "type_fa", "design", "face", "confidence",
                            "type_scores", "design_scores", "face_scores",
                            "type_margin", "method", "forced", "evidence") if k in cls},
        "fields": fields,
        "validation": report.to_dict(),
        "warnings": warnings + ext.warnings,
        "timing_ms": {"ocr": round((time.perf_counter() - t_ocr) * 1000)},
    })
    return base


def _link_pairs(results: list[dict], group_id: str):
    """Link the front and back of the same document (spec §4.1)."""
    done = set()
    for i, a in enumerate(results):
        if i in done or not a.get("document"):
            continue
        for j in range(i + 1, len(results)):
            b = results[j]
            if j in done or not b.get("document"):
                continue
            same = (a["document"]["type"] == b["document"]["type"] == (a["document"]["type"]))
            if same and {a["document"]["face"], b["document"]["face"]} == {"front", "back"}:
                pid = f"{group_id}-{i}{j}"
                a["document"].update({"pair_id": pid, "complete": True})
                b["document"].update({"pair_id": pid, "complete": True})
                done.update({i, j})
                break
    for i, r in enumerate(results):
        if i not in done and r.get("document"):
            r["document"]["complete"] = (r["document"]["face"] == "front" and False)
            if not any(w.get("code") == "W_SIDE_MISSING" for w in r.get("warnings", [])):
                r.setdefault("warnings", []).append({"code": "W_SIDE_MISSING",
                                                     "detail": "no complementary side in image"})
