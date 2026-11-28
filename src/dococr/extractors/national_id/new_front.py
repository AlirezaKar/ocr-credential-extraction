"""کارت هوشمند ملی — new design, FRONT face."""
from __future__ import annotations
from ..base import Extractor, ExtractionContext, ExtractionResult
from ..registry import register
from ...ocr.regions import find_label, value_left_of
from ...normalize import (
    clean_value_edges, is_persian_text, parse_national_code,
    format_national_code, national_code_valid, parse_jalali,
    format_jalali, jalali_to_iso, digits_as_date,
)


@register
class NationalIdNewFront(Extractor):
    document_type = "national_id"
    design = "new"
    face = "front"
    schema_key = "national_id"

    def probe_labels(self) -> list[str]:
        return ["شماره ملی", "نام خانوادگی", "نام پدر", "پایان اعتبار"]

    def extract(self, ctx: ExtractionContext) -> ExtractionResult:
        fm = ctx.field_map
        labels_map = fm.get("labels", {})
        fields: dict = {}

        label_nodes = {}
        for key, labs in labels_map.items():
            node, score, _ = find_label(ctx.nodes, labs)
            if node is not None and score >= 0.60:
                label_nodes[key] = node
        excluded = list(label_nodes.values())
        excluded_norms = {n.norm for n in excluded}

        def value_for(key):
            ln = label_nodes.get(key)
            if ln is None:
                return None
            return value_left_of(ln, ctx.nodes, exclude=excluded,
                                 exclude_norms=excluded_norms, row_tol=0.85)

        for key in ("first_name", "last_name", "father_name"):
            n = value_for(key)
            val = clean_value_edges(n.text) if n else ""
            if val and is_persian_text(val):
                fields[key] = self.field(val, n, raw=n.text, confidence=n.score, validation="pass")
            else:
                fields[key] = self.missing({"reason": "value_not_readable" if n else "label_not_found"})
                ctx.warn("W_FIELD_NOT_FOUND", key)

        # national_code
        nc_node = value_for("national_code")
        code = parse_national_code(nc_node.text) if nc_node else None
        if code:
            ok = national_code_valid(code)
            fields["national_code"] = self.field(
                code, nc_node, raw=nc_node.text, confidence=nc_node.score,
                validation="pass" if ok else "checksum_fail",
                warning=None if ok else "W_FIELD_LOW_CONF",
            )
            fields["national_code_formatted"] = self.field(
                format_national_code(code), nc_node, raw=nc_node.text, confidence=nc_node.score,
                validation="pass" if ok else "checksum_fail",
            )
        else:
            fields["national_code"] = self.missing({"reason": "value_not_readable" if nc_node else "label_not_found"})
            ctx.warn("W_FIELD_NOT_FOUND", "national_code")

        # dates: birth_date_jalali, valid_until_jalali
        for j_key, iso_key, lbl_key in (
            ("birth_date_jalali", "birth_date_iso", "birth_date_jalali"),
            ("valid_until_jalali", "valid_until_iso", "valid_until_jalali"),
        ):
            dn = value_for(lbl_key)
            j = (parse_jalali(dn.text) or digits_as_date(dn.text)) if dn else None
            if j:
                fields[j_key] = self.field(format_jalali(*j), dn, raw=dn.text, confidence=dn.score, validation="pass")
                fields[iso_key] = self.field(jalali_to_iso(*j), dn, raw=dn.text, confidence=dn.score, validation="pass")
            else:
                fields[j_key] = self.missing({"reason": "value_not_readable" if dn else "label_not_found"})
                ctx.warn("W_FIELD_NOT_FOUND", j_key)

        return ExtractionResult(
            fields=fields,
            warnings=ctx.warnings,
            debug={"labels_found": {k: v.text for k, v in label_nodes.items()}},
        )
