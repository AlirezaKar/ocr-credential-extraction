"""Cross-field / per-field validation (spec §7.7)."""
from __future__ import annotations
from dataclasses import dataclass, field
from ..normalize.ids import national_code_valid
from ..normalize.dates import is_valid_jalali, parse_jalali
from ..normalize.numbers import only_digits
from ..normalize.script import to_ascii_canonical


@dataclass
class ValidationReport:
    checks: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def add(self, field_name: str, rule: str, result: str, detail: str | None = None):
        entry = {"field": field_name, "rule": rule, "result": result}
        if detail:
            entry["detail"] = detail
        self.checks.append(entry)
        if result == "fail":
            self.errors.append(f"{field_name}:{rule}")
        return entry

    @property
    def passed(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict:
        return {"passed": self.passed, "checks": self.checks,
                "errors": self.errors, "warnings": self.warnings}


def validate_fields(fields: dict, doc_type: str, face: str) -> ValidationReport:
    """Validation always works on the ASCII form; the envelope stores Persian."""
    rep = ValidationReport()

    def val(key):
        f = fields.get(key)
        if not isinstance(f, dict):
            return None
        v = f.get("value_ascii", f.get("value"))
        return to_ascii_canonical(v) if isinstance(v, str) else v

    if (nc := val("national_code")):
        rep.add("national_code", "mod11_check_digit",
                "pass" if national_code_valid(nc) else "checksum_fail")
    for key in ("birth_date_jalali", "valid_until_jalali", "issue_date_jalali", "expiry_date_jalali"):
        if (d := val(key)):
            ok = bool(parse_jalali(d)) or bool(is_valid_jalali(*[int(p) for p in d.split("/")]))
            rep.add(key, "valid_jalali_date", "pass" if ok else "fail")
    if (pc := val("postal_code")):
        d = only_digits(pc)
        rep.add("postal_code", "ten_digits",
                "pass" if len(d) == 10 and d[0] != "0" else "fail")
    if (bcn := val("birth_certificate_number")):
        d = only_digits(bcn)
        rep.add("birth_certificate_number", "digit_length_1_10",
                "pass" if d and 1 <= len(d) <= 10 else "fail")
    if (fields.get("long_number_digits") or {}).get("value"):
        ln = {"value": val("long_number_digits")}
        segs = (fields.get("long_number_segments") or {}).get("value_ascii") \
            or (fields.get("long_number_segments") or {}).get("value") or {}
        segs = {k: to_ascii_canonical(v) for k, v in segs.items()} if segs else {}
        ok = len(ln.get("value") or "") == 19 and all(
            len(segs.get(k, "")) == L for k, L in
            zip(("seg1", "seg2", "seg3", "seg4"), (9, 2, 3, 5)))
        rep.add("long_number", "segment_lengths_9_2_3_5", "pass" if ok else "format_mismatch")

    if val("birth_date_jalali") and val("valid_until_jalali"):
        by = parse_jalali(val("birth_date_jalali"))
        vy = parse_jalali(val("valid_until_jalali"))
        if by and vy:
            rep.add("valid_until_jalali", "after_birth_date",
                    "pass" if (vy[0], vy[1], vy[2]) > (by[0], by[1], by[2]) else "fail")
    return rep
