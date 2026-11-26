"""Digit normalisation (spec §7.7 rule 1)."""
from __future__ import annotations
import re

_FA = "۰۱۲۳۴۵۶۷۸۹"
_AR = "٠١٢٣٤٥٦٧٨٩"
_TABLE = {ord(c): str(i) for i, c in enumerate(_FA)}
_TABLE |= {ord(c): str(i) for i, c in enumerate(_AR)}
_DIGIT_TRANS = str.maketrans(_TABLE)
DIGIT_RE = re.compile(r"[0-9۰-۹٠-٩]")


def fa_to_ascii_digits(text: str) -> str:
    return text.translate(_DIGIT_TRANS)


def only_digits(text: str) -> str:
    return re.sub(r"\D", "", fa_to_ascii_digits(text))


def digit_runs(text: str, min_len: int = 1) -> list[str]:
    """Return maximal runs of digits (after normalisation), preserving group separators."""
    asc = fa_to_ascii_digits(text)
    return [m for m in re.findall(r"[0-9][0-9\-\s\u200c]*[0-9]", asc)
            if len(only_digits(m)) >= min_len]


def format_grouped(digits: str, groups: tuple[int, ...], sep: str = "-") -> str:
    """'1234567890' + (3,6,1) -> '123-456789-0' (only if lengths match)."""
    d = only_digits(digits)
    if sum(groups) != len(d):
        return d
    out, i = [], 0
    for g in groups:
        out.append(d[i:i + g]); i += g
    return sep.join(out)
