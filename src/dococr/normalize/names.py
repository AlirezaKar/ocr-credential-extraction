"""Persian/Arabic text normalisation (spec §7.7 rule 2). MANDATORY for label matching."""
from __future__ import annotations
import re

# Arabic codepoints the recogniser emits for Persian words (measured, §14.1a F4)
_CHAR_MAP = {
    "\u0643": "\u06a9",  # ك -> ک
    "\u064a": "\u06cc",  # ي -> ی
    "\u0649": "\u06cc",  # ى -> ی
    "\u0629": "\u0647",  # ة -> ه
    "\u0626": "\u06cc",  # ئ -> ی  (شناسائي -> شناسایی; matching only)
    "\u0623": "\u0627",  # أ -> ا
    "\u0625": "\u0627",  # إ -> ا
    "\u0624": "\u0648",  # ؤ -> و
    "\u06c0": "\u0647",  # ۀ -> ه
    "\u200c": " ",       # ZWNJ -> space
    "\u0640": "",        # tatweel
    "\u066b": ".", "\u066c": ",",
    "\u060c": ",",       # Arabic comma
}
_TRANS = str.maketrans(_CHAR_MAP)
_WS = re.compile(r"\s+")
_EDGE = re.compile(r"^[\s:.,\-_|/\\()\[\]]+|[\s:.,\-_|/\\()\[\]]+$")
PERSIAN_LETTERS = re.compile(r"^[\u0600-\u06FF\u200c\s\u064b-\u0652]+$")


def normalize_fa_text(text: str) -> str:
    """Normalise for MATCHING. Never applied to a field's `raw` value."""
    if not text:
        return ""
    t = text.translate(_TRANS)
    t = t.replace("\u064b", "").replace("\u0651", "")  # stray diacritics
    t = _WS.sub(" ", t).strip()
    return t


def clean_value_edges(text: str) -> str:
    """Strip label punctuation/separators from an extracted value."""
    return _EDGE.sub("", normalize_fa_text(text)).strip()


def is_persian_text(text: str) -> bool:
    t = clean_value_edges(text)
    return bool(t) and bool(PERSIAN_LETTERS.match(t)) and not re.search(r"[0-9]", t)
