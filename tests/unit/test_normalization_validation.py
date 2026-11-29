from document_ocr.extraction.normalize_text import normalize_text
from document_ocr.extraction.validation import iranian_national_id_valid, valid_date, validate
from document_ocr.templates.schema import DateRule, NormalizationConfig, ValidationRules


def test_normalization_is_configurable_and_keeps_zwnj():
    raw = "  يكي\u200cاز  كالاها  ۱۲٣٤  "
    value, changes = normalize_text(raw, NormalizationConfig())
    assert value == "یکی\u200cاز کالاها 1234"
    assert changes == ["arabic_letters_to_persian", "digits_to_ascii", "whitespace_normalized"]
    assert raw == "  يكي\u200cاز  كالاها  ۱۲٣٤  "
    assert normalize_text("12٣", NormalizationConfig(digits="persian"))[0] == "۱۲۳"
    assert normalize_text(
        "  ي ۱ ", NormalizationConfig(persian_characters=False, digits="preserve", whitespace=False)
    ) == ("  ي ۱ ", [])


def test_validation_statuses_and_rules():
    assert validate("anything", ValidationRules()) == ("not_configured", [])
    assert validate("", ValidationRules(min_length=3)) == ("not_applicable", [])
    assert validate("", ValidationRules(required=True)) == ("failed", ["required"])
    rules = ValidationRules(required=True, min_length=2, max_length=5, allowed_pattern="[A-Z]+")
    assert validate("AB", rules) == ("passed", [])
    assert validate("a", rules) == ("failed", ["min_length", "allowed_pattern"])
    assert validate("12a", ValidationRules(numeric_only=True))[1] == ["numeric_only"]
    assert validate("۱۲۳", ValidationRules(numeric_only=True))[0] == "passed"


def test_checksum_and_dates():
    assert iranian_national_id_valid("0084575948")
    assert iranian_national_id_valid("۰۰۸۴۵۷۵۹۴۸")
    for value in ("0084575949", "0000000000", "008457594", "abcdefghij"):
        assert not iranian_national_id_valid(value)
    jalali = DateRule(calendar="jalali")
    assert valid_date("۱۴۰۳/۱۲/۳۰", jalali)
    assert not valid_date("1402/12/30", jalali)
    assert not valid_date("1403/13/01", jalali)
    assert not valid_date("1403/1/01", jalali)
    assert valid_date("2024-02-29", DateRule(format="YYYY-MM-DD", calendar="gregorian"))
    assert not valid_date("2023-02-29", DateRule(format="YYYY-MM-DD", calendar="gregorian"))


def test_regex_has_bounded_execution_for_untrusted_ocr_text():
    rules = ValidationRules(allowed_pattern="(a+)+")
    status, errors = validate("a" * 4095 + "!", rules)
    assert status == "failed"
    assert errors == ["allowed_pattern_timeout"]


def test_spaces_are_not_silently_removed_from_numeric_values():
    value, transformations = normalize_text("۰ ۰۸۴۵۷۵۹۴۸", NormalizationConfig())
    assert value == "0 084575948"
    status, errors = validate(
        value,
        ValidationRules(required=True, length=10, numeric_only=True, national_id_checksum=True),
    )
    assert status == "failed"
    assert {"length", "numeric_only", "national_id_checksum"} <= set(errors)
    assert "digits_to_ascii" in transformations
