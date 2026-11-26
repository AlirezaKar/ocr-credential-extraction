"""Jalali <-> Gregorian conversion, no external dependency (spec §7.7 rule 3)."""
from __future__ import annotations
import re
from .numbers import fa_to_ascii_digits, only_digits

JALALI_DATE_RE = re.compile(r"(1[23][0-9]{2}|14[0-9]{2})\s*[/\-\.]\s*([0-9]{1,2})\s*[/\-\.]\s*([0-9]{1,2})")


def _g2j(gy: int, gm: int, gd: int) -> tuple[int, int, int]:
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy - 1600
    gm2 = gm - 1
    gd2 = gd - 1
    g_day_no = 365 * gy2 + (gy2 + 3) // 4 - (gy2 + 99) // 100 + (gy2 + 399) // 400
    g_day_no += g_d_m[gm2] + gd2
    if gm > 2 and ((gy % 4 == 0 and gy % 100 != 0) or gy % 400 == 0):
        g_day_no += 1
    j_day_no = g_day_no - 79
    j_np = j_day_no // 12053
    j_day_no %= 12053
    jy = 979 + 33 * j_np + 4 * (j_day_no // 1461)
    j_day_no %= 1461
    if j_day_no >= 366:
        jy += (j_day_no - 1) // 365
        j_day_no = (j_day_no - 1) % 365
    jm, jd = 0, j_day_no
    for i in range(11):
        md = 31 if i < 6 else 30
        if jd < md:
            jm = i + 1
            break
        jd -= md
    else:
        jm, jd = 12, jd + 1
    return jy, jm, jd + 1


def _j2g(jy: int, jm: int, jd: int) -> tuple[int, int, int]:
    jy2, jm2, jd2 = jy - 979, jm - 1, jd - 1
    j_day_no = 365 * jy2 + (jy2 // 33) * 8 + ((jy2 % 33) + 3) // 4
    for i in range(jm2):
        j_day_no += 31 if i < 6 else 30
    j_day_no += jd2
    g_day_no = j_day_no + 79
    gy = 1600 + 400 * (g_day_no // 146097)
    g_day_no %= 146097
    leap = True
    if g_day_no >= 36525:
        g_day_no -= 1
        gy += 100 * (g_day_no // 36524)
        g_day_no %= 36524
        if g_day_no >= 365:
            g_day_no += 1
        else:
            leap = False
    gy += 4 * (g_day_no // 1461)
    g_day_no %= 1461
    if g_day_no >= 366:
        leap = False
        g_day_no -= 1
        gy += g_day_no // 365
        g_day_no %= 365
    md = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    gm = 0
    while gm < 12 and g_day_no >= md[gm]:
        g_day_no -= md[gm]
        gm += 1
    return gy, gm + 1, g_day_no + 1


def parses_as_jalali_year(y: int) -> bool:
    return 1220 <= y <= 1520


# 33-year cycle leap set (matches the official Iranian calendar for 1200-1500)
_LEAP_REMAINDERS = (1, 5, 9, 13, 17, 22, 26, 30)


def is_leap_jalali(y: int) -> bool:
    return (y % 33) in _LEAP_REMAINDERS


def is_valid_jalali(y: int, m: int, d: int) -> bool:
    if not (parses_as_jalali_year(y) and 1 <= m <= 12 and 1 <= d <= 31):
        return False
    if m <= 6:
        return d <= 31
    if m <= 11:
        return d <= 30
    return d <= (30 if is_leap_jalali(y) else 29)   # Esfand


def parse_jalali(text: str) -> tuple[int, int, int] | None:
    """Find the first Jalali-ish date in text -> (y, m, d) normalised, or None."""
    asc = fa_to_ascii_digits(text or "")
    for m in JALALI_DATE_RE.finditer(asc):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if is_valid_jalali(y, mo, d):
            return y, mo, d
    return None


def jalali_to_iso(y: int, m: int, d: int) -> str:
    gy, gm, gd = _j2g(y, m, d)
    return f"{gy:04d}-{gm:02d}-{gd:02d}"


def format_jalali(y: int, m: int, d: int) -> str:
    return f"{y:04d}/{m:02d}/{d:02d}"


def gregorian_to_jalali(gy: int, gm: int, gd: int) -> str:
    y, m, d = _g2j(gy, gm, gd)
    return format_jalali(y, m, d)


def digits_as_date(text: str) -> tuple[int, int, int] | None:
    """Fallback for '13800101' style runs."""
    d = only_digits(text or "")
    if len(d) == 8 and parses_as_jalali_year(int(d[:4])):
        y, m, dd = int(d[:4]), int(d[4:6]), int(d[6:])
        if is_valid_jalali(y, m, dd):
            return y, m, dd
    return None
