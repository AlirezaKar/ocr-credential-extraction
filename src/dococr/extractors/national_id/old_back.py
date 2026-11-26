"""کارت ملی — old design, BACK face (spec §7.1.2).

Fields (owner-confirmed): postal_code · valid_until · long_number · barcode
"""
from __future__ import annotations
from ..base import Extractor, ExtractionContext, ExtractionResult
from ..registry import register
from ...ocr.regions import find_label, value_left_of, find_inline, find_by_regex
from ...normalize import (parse_jalali, format_jalali, jalali_to_iso, only_digits,
                          split_long_number, digits_as_date)


@register
class NationalIdOldBack(Extractor):
    document_type = "national_id"
    design = "old"
    face = "back"
    schema_key = "national_id"

    def probe_labels(self) -> list[str]:
        return ["کد پستی", "اعتبار دارد"]

    def extract(self, ctx: ExtractionContext) -> ExtractionResult:
        fm = ctx.field_map
        labels_map = fm.get("labels", {})
        inline = fm.get("inline", {})
        rois = fm.get("rois", {})
        fields: dict = {}

        label_nodes = {}
        for key, labs in labels_map.items():
            node, score, _ = find_label(ctx.nodes, labs)
            if node is not None and score >= 0.62:
                label_nodes[key] = node
        excluded = list(label_nodes.values())
        excluded_norms = {n.norm for n in excluded}

        # --- postal code (label is often MISSED by OCR on this design -> ROI fallback)
        node = None
        if (ln := label_nodes.get("postal_code")) is not None:
            node = value_left_of(ln, ctx.nodes, exclude=excluded, exclude_norms=excluded_norms)
        code = only_digits(node.text) if node else ""
        if len(code) != 10:
            hit = find_by_regex(ctx.nodes, r"[0-9]{5}\s*[-\u2013]?\s*[0-9]{5}", roi=rois.get("postal_code"))
            if hit:
                node, code = hit, only_digits(hit.text)
        if len(code) != 10:
            fields["postal_code"] = self.missing({"reason": "not_readable"})
            fields["postal_code_formatted"] = self.missing()
            ctx.warn("W_FIELD_NOT_FOUND", "postal_code")
        else:
            fields["postal_code"] = self.field(code, node, raw=node.text if node else None,
                                               confidence=node.score if node else None,
                                               validation="pass" if code[0] != "0" else "fail")
            fields["postal_code_formatted"] = self.field(f"{code[:5]}-{code[5:]}", node,
                                                         validation="pass")

        # --- valid until: value printed INSIDE the sentence
        vnode = find_inline(ctx.nodes, inline.get("valid_until_jalali", {}).get("right_anchor", "این کارت تا تاریخ"),
                            inline.get("valid_until_jalali", {}).get("left_anchor", "اعتبار دارد"))
        parsed = parse_jalali(vnode.text) if vnode else None
        if parsed is None:
            hit = find_by_regex(ctx.nodes, r"1[23-4][0-9]{2}\s*[/\-]\s*[0-9]{1,2}\s*[/\-]\s*[0-9]{1,2}",
                                roi=rois.get("valid_until_jalali"))
            if hit:
                vnode = hit
                parsed = parse_jalali(hit.text) or digits_as_date(hit.text)
        if parsed is None:
            fields["valid_until_jalali"] = self.missing({"reason": "date_not_readable"})
            fields["valid_until_iso"] = self.missing()
            ctx.warn("W_FIELD_NOT_FOUND", "valid_until")
        else:
            fields["valid_until_jalali"] = self.field(format_jalali(*parsed), vnode,
                                                      raw=vnode.text if vnode else None,
                                                      confidence=vnode.score if vnode else None,
                                                      validation="pass")
            fields["valid_until_iso"] = self.field(jalali_to_iso(*parsed), vnode, validation="pass")

        # --- long number (bottom-left, 9-2-3-5)
        ln_node = find_by_regex(ctx.nodes, r"[0-9][0-9\-\s]{16,}[0-9]", roi=rois.get("long_number"))
        parsed_ln = split_long_number(ln_node.text) if ln_node else None
        if parsed_ln is None and ln_node is not None:
            d = only_digits(ln_node.text)
            if len(d) == 19:
                parsed_ln = {"raw": d, "digits": d,
                             "segments": {"seg1": d[:9], "seg2": d[9:11],
                                          "seg3": d[11:14], "seg4": d[14:]},
                             "lengths_ok": True}
        if parsed_ln is None:
            fields["long_number_digits"] = self.missing({"reason": "not_readable"})
            ctx.warn("W_FIELD_NOT_FOUND", "long_number")
        else:
            fields["long_number_raw"] = self.field(parsed_ln["raw"], ln_node, raw=ln_node.text,
                                                   confidence=ln_node.score, validation="pass")
            fields["long_number_digits"] = self.field(parsed_ln["digits"], ln_node, validation="pass")
            fields["long_number_segments"] = self.field(parsed_ln["segments"], ln_node,
                                                        validation="pass")

        # --- barcode (printed on this design)
        bc = ctx.visual.get("barcode", {"present": False, "text": None})
        fields["barcode"] = self.field(
            {"present": bc["present"], "text": bc["text"]},
            confidence=0.85 if bc["text"] else 0.5,
            validation="pass" if bc["text"] else ("unverified" if bc["present"] else "absent"),
            warning=None if bc["text"] else ("W_BARCODE_UNDECODED" if bc["present"] else None))

        return ExtractionResult(fields=fields, warnings=ctx.warnings,
                                debug={"labels_found": {k: v.text for k, v in label_nodes.items()}})
