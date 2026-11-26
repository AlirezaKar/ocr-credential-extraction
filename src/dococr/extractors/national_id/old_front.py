"""کارت ملی — old design, FRONT face (spec §7.1.1).

Field list is the owner-confirmed one:
  national_code · first_name · last_name · birth_date · birth_certificate_number
  father_name · portrait · red_serial
"""
from __future__ import annotations
import cv2
from ..base import Extractor, ExtractionContext, ExtractionResult
from ..registry import register
from ...ocr.regions import find_label, value_left_of, find_by_regex
from ...ocr.engine import read_nodes
from ...ocr import colored
from ...normalize import (clean_value_edges, is_persian_text, parse_national_code,
                          format_national_code, national_code_valid, parse_jalali,
                          format_jalali, jalali_to_iso, only_digits, digits_as_date)
from ...normalize.ids import NATIONAL_CODE_RE

RED_SERIAL_EXPECTED = (8, 10)     # printed length range observed on this design


@register
class NationalIdOldFront(Extractor):
    document_type = "national_id"
    design = "old"
    face = "front"
    schema_key = "national_id"

    def probe_labels(self) -> list[str]:
        return ["شماره ملی", "نام خانوادگی", "نام پدر"]

    def extract(self, ctx: ExtractionContext) -> ExtractionResult:
        fm = ctx.field_map
        labels_map = fm.get("labels", {})
        rois = fm.get("rois", {})
        fields: dict = {}

        # --- pass 1: locate every label node (they are also excluded from value search)
        label_nodes = {}
        for key, labs in labels_map.items():
            node, score, kind = find_label(ctx.nodes, labs)
            if node is not None and score >= 0.62:
                label_nodes[key] = node
        excluded = [n for n in label_nodes.values()]
        excluded_norms = {n.norm for n in excluded}

        def value_for(key):
            ln = label_nodes.get(key)
            if ln is None:
                return None
            return value_left_of(ln, ctx.nodes, exclude=excluded,
                                 exclude_norms=excluded_norms, row_tol=0.85)

        # --- text fields -------------------------------------------------
        for key in ("first_name", "last_name", "father_name"):
            n = value_for(key)
            val = clean_value_edges(n.text) if n else ""
            if val and is_persian_text(val):
                fields[key] = self.field(val, n, raw=n.text, confidence=n.score,
                                         validation="pass")
            else:
                fields[key] = self.missing({"reason": "value_not_readable" if n else "label_not_found"})
                ctx.warn("W_FIELD_NOT_FOUND", key)

        # --- national code ----------------------------------------------
        fields.update(self._national_code(ctx, value_for("national_code"), rois, label_nodes))

        # --- birth date --------------------------------------------------
        fields.update(self._date_field(ctx, "birth_date_jalali",
                                       value_for("birth_date_jalali"), rois,
                                       label_nodes, "birth_date_jalali"))

        # --- birth certificate number ------------------------------------
        fields.update(self._bcn(ctx, value_for("birth_certificate_number"), rois))

        # --- portrait (owner field #7) -----------------------------------
        p = ctx.visual["portrait"]
        fields["portrait"] = self.field(
            {"present": p["present"], "bbox": p["best"]["rel_bbox"] if p["present"] else None},
            confidence=0.9 if p["present"] else 0.6,
            validation="pass" if p["present"] else "fail",
            warning=None if p["present"] else "W_FIELD_NOT_FOUND")

        # --- red serial (owner field #8) ---------------------------------
        fields["red_serial"] = self._red_serial(ctx, rois)

        return ExtractionResult(fields=fields, warnings=ctx.warnings,
                                debug={"labels_found": {k: v.text for k, v in label_nodes.items()}})

    # ------------------------------------------------------------------ helpers
    def _national_code(self, ctx, node, rois, label_nodes):
        out, src = {}, None
        if node is not None:
            code = parse_national_code(node.text)
            if code:
                src = node
        if src is None:
            hit = find_by_regex(ctx.nodes, NATIONAL_CODE_RE, roi=rois.get("national_code"))
            if hit:
                src = hit
                code = parse_national_code(hit.text)
        if src is None:
            return {"national_code": self.missing({"reason": "not_readable"}),
                    "national_code_formatted": self.missing()}
        ok = national_code_valid(code)
        out["national_code"] = self.field(code, src, raw=src.text, confidence=src.score,
                                          validation="pass" if ok else "checksum_fail",
                                          warning=None if ok else "W_FIELD_LOW_CONF")
        out["national_code_formatted"] = self.field(format_national_code(code), src,
                                                    confidence=src.score,
                                                    validation="pass" if ok else "checksum_fail")
        if not ok:
            ctx.warn("W_FIELD_LOW_CONF", "national_code checksum did not verify")
        return out

    def _date_field(self, ctx, out_key, node, rois, label_nodes, roi_key):
        parsed = parse_jalali(node.text) if node else None
        src = node if parsed else None
        if parsed is None:
            hit = find_by_regex(ctx.nodes, r"1[23-4][0-9]{2}\s*[/\-]\s*[0-9]{1,2}\s*[/\-]\s*[0-9]{1,2}",
                                roi=rois.get(roi_key))
            if hit:
                parsed = parse_jalali(hit.text) or digits_as_date(hit.text)
                src = hit
        if parsed is None:
            ctx.warn("W_FIELD_NOT_FOUND", out_key)
            return {out_key: self.missing({"reason": "date_not_readable"}),
                    out_key.replace("jalali", "iso"): self.missing()}
        j = format_jalali(*parsed)
        return {out_key: self.field(j, src, raw=src.text if src else None,
                                    confidence=src.score if src else None, validation="pass"),
                out_key.replace("jalali", "iso"): self.field(jalali_to_iso(*parsed), src,
                                                             validation="pass")}

    def _bcn(self, ctx, node, rois):
        digits = only_digits(node.text)[:10] if node else ""
        src = node if digits else None
        if not digits:
            hit = find_by_regex(ctx.nodes, r"^[0-9]{3,7}$", roi=rois.get("birth_certificate_number"))
            if hit:
                src, digits = hit, only_digits(hit.text)[:10]
        if not digits:
            ctx.warn("W_FIELD_NOT_FOUND", "birth_certificate_number")
            return {"birth_certificate_number": self.missing({"reason": "not_readable"})}
        return {"birth_certificate_number": self.field(digits, src, raw=src.text,
                                                       confidence=src.score, validation="pass")}

    def _red_serial(self, ctx, rois):
        roi = rois.get("red_serial")
        if not roi:
            return self.missing({"reason": "roi_undefined"})
        H, W = ctx.img.shape[:2]
        x1, y1, x2, y2 = (int(roi[0] * W), int(roi[1] * H), int(roi[2] * W), int(roi[3] * H))
        crop = ctx.img[y1:y2, x1:x2]
        if crop.size == 0:
            return self.missing({"reason": "empty_roi"})
        res = colored.extract(crop, lambda im: read_nodes(im, min_score=0.05),
                              expected=RED_SERIAL_EXPECTED)
        src = {"bbox": [x1, y1, x2 - x1, y2 - y1],
               "rel_bbox": [round(roi[0], 4), round(roi[1], 4),
                            round(roi[2] - roi[0], 4), round(roi[3] - roi[1], 4)],
               "glyph_components": res["n_components"], "attempts": res["attempts"]}
        if not res["accepted"]:
            # honest failure: a partial read is diagnostics, never a value
            ctx.warn("W_FIELD_NOT_FOUND", "red_serial: not recoverable at this resolution")
            if res.get("partial_digits"):
                src["partial_read_masked"] = res["partial_digits"]
            # what the whole-frame OCR saw in that band (typically truncated -> rejected)
            seen = [n.text for n in ctx.nodes
                    if roi[0] <= n.rel[0] + n.rel[2] / 2 <= roi[2]
                    and roi[1] <= n.rel[1] + n.rel[3] / 2 <= roi[3]
                    and any(ch.isdigit() or "۰" <= ch <= "۹" for ch in n.text)]
            if seen:
                src["rejected_frame_reads"] = seen
            return self.missing({"reason": "not_recoverable", **src})
        return self.field(res["digits"], confidence=res["score"], source_extra=src,
                          validation="pass")
