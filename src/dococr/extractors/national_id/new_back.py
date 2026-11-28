"""کارت هوشمند ملی — new design, BACK face."""
from __future__ import annotations
import re
from ..base import Extractor, ExtractionContext, ExtractionResult
from ..registry import register

_SERIAL_RE = re.compile(r"\b([0-9][A-Z][0-9]{7,9}|[0-9A-Z]{8,12})\b")


@register
class NationalIdNewBack(Extractor):
    document_type = "national_id"
    design = "new"
    face = "back"
    schema_key = "national_id"

    def probe_labels(self) -> list[str]:
        return ["National Organization For", "Civil Registration", "ثبت احوال"]

    def extract(self, ctx: ExtractionContext) -> ExtractionResult:
        fields: dict = {}
        serial_node, serial_val = None, ""
        for n in ctx.nodes:
            txt = (n.text or "").strip().upper()
            m = _SERIAL_RE.search(txt)
            if m and any(c.isdigit() for c in m.group(1)) and any(c.isalpha() for c in m.group(1)):
                serial_node, serial_val = n, m.group(1)
                break

        if serial_val:
            fields["card_serial"] = self.field(
                serial_val, serial_node, raw=serial_node.text,
                confidence=serial_node.score, validation="pass",
            )
        else:
            fields["card_serial"] = self.missing({"reason": "value_not_readable"})
            ctx.warn("W_FIELD_NOT_FOUND", "card_serial")

        return ExtractionResult(fields=fields, warnings=ctx.warnings)
