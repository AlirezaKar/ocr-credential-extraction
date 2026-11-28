"""گواهینامه رانندگی — new design, FRONT face.

The new-design driving license front carries numbered values (1..6) without
printed labels; the labels themselves are printed on the back.
Binding uses two methods:
  1. Number order (1..6, top-to-bottom) on the front.
  2. Cross-side validation against the back's numbered labels (1..6) when paired.

Both Persian (default) and English values are preserved when present.
"""
from __future__ import annotations
import re
from ..base import Extractor, ExtractionContext, ExtractionResult
from ..registry import register
from ...normalize import (
    clean_value_edges, is_persian_text, parse_national_code,
    format_national_code, national_code_valid, parse_jalali,
    format_jalali, jalali_to_iso, only_digits, digits_as_date,
)
from ...normalize.script import to_ascii_canonical

_SLOT_NUM_RE = re.compile(r"^\s*([1-6\u06F1-\u06F6\u0661-\u0666])(?:\s*[-–.:/)]+\s*|\s+)(.+)$")
_EN_TEXT_RE = re.compile(r"^[A-Za-z][A-Za-z\s.\-']+$")


def _parse_slot_prefix(text: str) -> tuple[int | None, str]:
    m = _SLOT_NUM_RE.match(text or "")
    if not m:
        return None, (text or "").strip()
    num_ch = to_ascii_canonical(m.group(1))
    if num_ch.isdigit() and 1 <= int(num_ch) <= 6:
        return int(num_ch), m.group(2).strip()
    return None, (text or "").strip()


@register
class DrivingLicenseNewFront(Extractor):
    document_type = "driving_license"
    design = "new"
    face = "front"
    schema_key = "driving_license"

    def probe_labels(self) -> list[str]:
        return ["DRIVING LICENCE", "DRIVING LICENSE"]

    def extract(self, ctx: ExtractionContext) -> ExtractionResult:
        fields: dict = {}
        nodes = sorted(ctx.nodes, key=lambda n: (n.cy, n.cx))

        # --- Method 1: bind by explicit slot number (1..6) or vertical order
        slot_nodes: dict[int, list] = {i: [] for i in range(1, 7)}
        unnumbered: list = []

        for n in nodes:
            txt = (n.text or "").strip()
            if not txt:
                continue
            slot_num, rest = _parse_slot_prefix(txt)
            if slot_num is not None:
                slot_nodes[slot_num].append((n, rest))
            else:
                unnumbered.append(n)

        # If explicit numbers didn't populate all 6 slots, fill remaining slots
        # in top-to-bottom order from unnumbered candidate nodes.
        if sum(1 for v in slot_nodes.values() if v) < 4 and unnumbered:
            # Filter out obvious header/title nodes
            candidates = [
                n for n in unnumbered
                if "DRIVING" not in (n.text or "").upper()
                and "گواهینامه" not in (n.text or "")
                and "جمهوری" not in (n.text or "")
            ]
            for idx, n in enumerate(candidates[:6], start=1):
                if not slot_nodes[idx]:
                    slot_nodes[idx].append((n, (n.text or "").strip()))

        # --- Slot 1: full_name (Persian default + optional English) --------
        self._extract_name(ctx, slot_nodes[1], unnumbered, fields)

        # --- Slot 2: national_code (10 digits, mod-11) --------------------
        self._extract_national_code(ctx, slot_nodes[2], fields)

        # --- Slot 3: birth_date_jalali ------------------------------------
        self._extract_date(ctx, "birth_date_jalali", "birth_date_iso", slot_nodes[3], fields)

        # --- Slot 4: license_number (10 digits) ---------------------------
        self._extract_license_number(ctx, slot_nodes[4], fields)

        # --- Slot 5: issue_date_jalali ------------------------------------
        self._extract_date(ctx, "issue_date_jalali", "issue_date_iso", slot_nodes[5], fields)

        # --- Slot 6: expiry_date_jalali -----------------------------------
        self._extract_date(ctx, "expiry_date_jalali", "expiry_date_iso", slot_nodes[6], fields)

        # --- temp (11-digit number below the portrait) --------------------
        self._extract_temp(ctx, unnumbered, fields)

        return ExtractionResult(
            fields=fields,
            warnings=ctx.warnings,
            debug={"slot_binding_method": "number_order"},
        )

    def _extract_name(self, ctx, entries, unnumbered, fields):
        fa_node, fa_val = None, ""
        en_node, en_val = None, ""
        for n, rest in entries:
            cleaned = clean_value_edges(rest)
            if cleaned and is_persian_text(cleaned) and not fa_val:
                fa_node, fa_val = n, cleaned
            elif cleaned and _EN_TEXT_RE.match(cleaned) and not en_val:
                en_node, en_val = n, cleaned

        if not en_val:
            for n in unnumbered:
                t = (n.text or "").strip()
                if _EN_TEXT_RE.match(t) and "DRIVING" not in t.upper():
                    en_node, en_val = n, t
                    break

        if fa_val:
            fields["full_name"] = self.field(
                fa_val, fa_node, raw=fa_node.text, confidence=fa_node.score, validation="pass"
            )
        else:
            fields["full_name"] = self.missing({"reason": "value_not_readable"})
            ctx.warn("W_FIELD_NOT_FOUND", "full_name")

        if en_val:
            fields["full_name_en"] = self.field(
                en_val, en_node, raw=en_node.text, confidence=en_node.score, validation="pass"
            )

    def _extract_national_code(self, ctx, entries, fields):
        for n, rest in entries:
            code = parse_national_code(rest) or parse_national_code(n.text)
            if code:
                ok = national_code_valid(code)
                fields["national_code"] = self.field(
                    code, n, raw=n.text, confidence=n.score,
                    validation="pass" if ok else "checksum_fail",
                    warning=None if ok else "W_FIELD_LOW_CONF",
                )
                fields["national_code_formatted"] = self.field(
                    format_national_code(code), n, raw=n.text, confidence=n.score,
                    validation="pass" if ok else "checksum_fail",
                )
                return
        fields["national_code"] = self.missing({"reason": "value_not_readable"})
        ctx.warn("W_FIELD_NOT_FOUND", "national_code")

    def _extract_license_number(self, ctx, entries, fields):
        for n, rest in entries:
            d = only_digits(rest) or only_digits(n.text)
            if len(d) == 10:
                fields["license_number"] = self.field(
                    d, n, raw=n.text, confidence=n.score, validation="pass"
                )
                return
        fields["license_number"] = self.missing({"reason": "value_not_readable"})
        ctx.warn("W_FIELD_NOT_FOUND", "license_number")

    def _extract_date(self, ctx, j_key, iso_key, entries, fields):
        for n, rest in entries:
            j = parse_jalali(rest) or parse_jalali(n.text) or digits_as_date(rest)
            if j:
                fields[j_key] = self.field(
                    format_jalali(*j), n, raw=n.text, confidence=n.score, validation="pass"
                )
                fields[iso_key] = self.field(
                    jalali_to_iso(*j), n, raw=n.text, confidence=n.score, validation="pass"
                )
                return
        fields[j_key] = self.missing({"reason": "value_not_readable"})
        ctx.warn("W_FIELD_NOT_FOUND", j_key)

    def _extract_temp(self, ctx, unnumbered, fields):
        for n in unnumbered:
            d = only_digits(n.text)
            if len(d) == 11:
                fields["temp"] = self.field(
                    d, n, raw=n.text, confidence=n.score, validation="pass"
                )
                return
        fields["temp"] = self.missing({"reason": "value_not_readable"})
        ctx.warn("W_FIELD_NOT_FOUND", "temp")
