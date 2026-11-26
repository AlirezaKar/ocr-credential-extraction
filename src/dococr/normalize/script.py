"""Single canonical output form: Persian script (spec §7.7 rule 1, owner requirement).

The owner's rule: whatever the document printed — English/ASCII digits, Arabic-Indic
digits, Arabic letter codepoints — every VALUE stored in the JSON is Persian:
    digits  0-9  ->  ۰-۹
    letters ك ي ى ة أ إ ؤ ئ  ->  ک ی ه ا ا و ی

`raw` is NEVER converted: it is the transcription of what the OCR actually saw, kept
for provenance/audit. `value` is the canonical form. Where a value contains digits we
also emit `value_ascii` so a backend can use numbers without re-parsing Persian.
"""
from __future__ import annotations
import re
from .numbers import fa_to_ascii_digits
from .names import normalize_fa_text
from ..config import output_policy

_ASCII_TO_FA = {ord(str(i)): chr(0x06F0 + i) for i in range(10)}
# Arabic-Indic (٠-٩ U+0660-0669) -> Persian (۰-۹ U+06F0-06F9); OCR of Persian text
# frequently returns these (spec §14.1a F4).
_AR_TO_FA = {0x0660 + i: chr(0x06F0 + i) for i in range(10)}
_FA_DIGIT_RE = re.compile(r"[\u06F0-\u06F9]")
_ASCII_DIGIT_RE = re.compile(r"[0-9]")


def to_persian_digits(text: str) -> str:
    return (text or "").translate(_ASCII_TO_FA).translate(_AR_TO_FA)


def has_digits(text: str) -> bool:
    t = text or ""
    return bool(_ASCII_DIGIT_RE.search(t) or _FA_DIGIT_RE.search(t) or
                re.search(r"[\u0660-\u0669]", t))


def to_canonical(text) -> str:
    """Persian letters + Persian digits. The stored form of every value."""
    if not isinstance(text, str):
        return text
    return to_persian_digits(normalize_fa_text(text))


def to_ascii_canonical(text) -> str:
    """Machine form: Persian letters, ASCII digits (used internally for validation)."""
    if not isinstance(text, str):
        return text
    return fa_to_ascii_digits(normalize_fa_text(text))


def is_ascii_preserved(key: str) -> bool:
    """Technical keys that must not be transliterated (ISO dates, MRZ, hashes, ids)."""
    pol = output_policy()
    if key in set(pol.get("ascii_preserved_keys", [])):
        return True
    if any(key.startswith(p) for p in pol.get("ascii_preserved_key_prefixes", [])):
        return True
    return any(key.endswith(s) for s in pol.get("ascii_preserved_key_suffixes", []))


def canonicalize_value(value, preserve: bool = False):
    """Recursively canonicalise strings inside a field value (str/dict/list)."""
    if preserve:
        return value
    if isinstance(value, str):
        return to_canonical(value)
    if isinstance(value, dict):
        return {k: canonicalize_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [canonicalize_value(v) for v in value]
    return value


def ascii_companion(value):
    """Same shape as `value`, digits in ASCII — only when there is something to convert."""
    if isinstance(value, str):
        return fa_to_ascii_digits(normalize_fa_text(value))
    if isinstance(value, dict):
        return {k: ascii_companion(v) for k, v in value.items()}
    if isinstance(value, list):
        return [ascii_companion(v) for v in value]
    return value


def value_contains_digits(value) -> bool:
    if isinstance(value, str):
        return has_digits(value)
    if isinstance(value, dict):
        return any(value_contains_digits(v) for v in value.values())
    if isinstance(value, list):
        return any(value_contains_digits(v) for v in value)
    return False
