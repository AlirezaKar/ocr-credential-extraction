from document_ocr.templates.schema import NormalizationConfig

_ARABIC_TO_PERSIAN = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک"})
_ASCII_DIGITS = "0123456789"
_PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
_ARABIC_DIGITS = "٠١٢٣٤٥٦٧٨٩"
_TO_ASCII = str.maketrans(_PERSIAN_DIGITS + _ARABIC_DIGITS, _ASCII_DIGITS * 2)
_TO_PERSIAN = str.maketrans(_ASCII_DIGITS + _ARABIC_DIGITS, _PERSIAN_DIGITS * 2)


def normalize_text(raw: str, config: NormalizationConfig) -> tuple[str, list[str]]:
    value = raw
    transformations = []
    if config.persian_characters:
        updated = value.translate(_ARABIC_TO_PERSIAN)
        if updated != value:
            transformations.append("arabic_letters_to_persian")
        value = updated
    if config.digits != "preserve":
        updated = value.translate(_TO_ASCII if config.digits == "ascii" else _TO_PERSIAN)
        if updated != value:
            transformations.append("digits_to_" + config.digits)
        value = updated
    if config.whitespace:
        updated = " ".join(value.split())
        if updated != value:
            transformations.append("whitespace_normalized")
        value = updated
    return value, transformations


def digits_to_ascii(value: str) -> str:
    return value.translate(_TO_ASCII)
