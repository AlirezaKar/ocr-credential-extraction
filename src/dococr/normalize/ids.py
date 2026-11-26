"""National code / long card number parsing + checksums (spec §7.7 rules 4-5)."""
from __future__ import annotations
import re
from .numbers import only_digits, format_grouped

NATIONAL_CODE_RE = re.compile(r"\b([0-9]{3})[\-\s]?([0-9]{6})[\-\s]?([0-9])\b")
LONG_NUMBER_RE = re.compile(r"([0-9]{9})[\-\s]?([0-9]{2})[\-\s]?([0-9]{3})[\-\s]?([0-9]{5})")
LONG_NUMBER_SEGMENTS = (9, 2, 3, 5)


def parse_national_code(text: str) -> str | None:
    """Return 10 raw digits from '123-456789-0', '1234567890' or '۱۲۳۴۵۶۷۸۹۰'."""
    from .numbers import fa_to_ascii_digits
    asc = fa_to_ascii_digits(text or "")
    m = NATIONAL_CODE_RE.search(asc)
    if m:
        return m.group(1) + m.group(2) + m.group(3)
    for run in re.findall(r"[0-9](?:[0-9\-]*[0-9])", asc):
        d = only_digits(run)
        if len(d) == 10:
            return d
        if len(d) == 9:  # left-padded reading
            return "0" + d
    return None


def format_national_code(digits: str) -> str:
    return format_grouped(digits, (3, 6, 1))


def national_code_valid(digits: str) -> bool:
    """Mod-11 check digit used on Iranian national codes."""
    d = only_digits(digits or "")
    if len(d) != 10 or len(set(d)) == 1:
        return False
    s = sum(int(d[i]) * (10 - i) for i in range(9))
    r = s % 11
    check = int(d[9])
    return check == r if r < 2 else check == 11 - r


def split_long_number(text: str) -> dict | None:
    """'123456789-12-345-67890' -> segments; validates 9-2-3-5."""
    from .numbers import fa_to_ascii_digits
    asc = fa_to_ascii_digits(text or "")
    m = LONG_NUMBER_RE.search(asc)
    if not m:
        return None
    segs = list(m.groups())
    return {
        "raw": "-".join(segs),
        "digits": "".join(segs),
        "segments": {"seg1": segs[0], "seg2": segs[1], "seg3": segs[2], "seg4": segs[3]},
        "lengths_ok": True,
    }
