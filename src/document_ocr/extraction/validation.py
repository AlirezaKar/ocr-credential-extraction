import datetime
import re

import jdatetime
import regex

from document_ocr.extraction.normalize_text import digits_to_ascii
from document_ocr.templates.schema import DateRule, ValidationRules


def iranian_national_id_valid(value: str) -> bool:
    value = digits_to_ascii(value)
    if not re.fullmatch(r"[0-9]{10}", value) or len(set(value)) == 1:
        return False
    remainder = sum(int(value[i]) * (10 - i) for i in range(9)) % 11
    check = remainder if remainder < 2 else 11 - remainder
    return int(value[9]) == check


def valid_date(value: str, rule: DateRule) -> bool:
    value = digits_to_ascii(value)
    patterns = {
        "YYYY/MM/DD": r"([0-9]{4})/([0-9]{2})/([0-9]{2})",
        "YYYY-MM-DD": r"([0-9]{4})-([0-9]{2})-([0-9]{2})",
        "YYYYMMDD": r"([0-9]{4})([0-9]{2})([0-9]{2})",
    }
    match = re.fullmatch(patterns[rule.format], value)
    if not match:
        return False
    year, month, day = map(int, match.groups())
    try:
        if rule.calendar == "jalali":
            jdatetime.date(year, month, day)
        else:
            datetime.date(year, month, day)
        return True
    except ValueError:
        return False


def validate(value: str, rules: ValidationRules) -> tuple[str, list[str]]:
    if not rules.configured():
        return "not_configured", []
    if not value:
        return ("failed", ["required"]) if rules.required else ("not_applicable", [])
    errors = []
    if rules.length is not None and len(value) != rules.length:
        errors.append("length")
    if rules.min_length is not None and len(value) < rules.min_length:
        errors.append("min_length")
    if rules.max_length is not None and len(value) > rules.max_length:
        errors.append("max_length")
    if rules.numeric_only and not value.isdecimal():
        errors.append("numeric_only")
    if rules.allowed_pattern is not None:
        try:
            if not regex.fullmatch(rules.allowed_pattern, value, timeout=0.05):
                errors.append("allowed_pattern")
        except TimeoutError:
            errors.append("allowed_pattern_timeout")
    if rules.date is not None and not valid_date(value, rules.date):
        errors.append("date")
    if rules.national_id_checksum and not iranian_national_id_valid(value):
        errors.append("national_id_checksum")
    return ("failed", errors) if errors else ("passed", [])
