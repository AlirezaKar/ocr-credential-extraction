"""Normalisation & checksum unit tests (spec §7.7)."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from dococr.normalize import (normalize_fa_text, parse_national_code, national_code_valid,
                              format_national_code, parse_jalali, jalali_to_iso,
                              format_jalali, split_long_number, only_digits, digits_as_date)


def test_arabic_to_persian_codepoints():
    # the recogniser emits Arabic codepoints for Persian text (measured, spec §14.1a F4)
    assert normalize_fa_text("شمارة ملى") == "شماره ملی"
    assert normalize_fa_text("كامبيز") == "کامبیز"
    assert normalize_fa_text("تاريخ تولد") == "تاریخ تولد"
    assert normalize_fa_text("شناسائي") == "شناسایی"


def test_digits_fa_ar_ascii():
    assert only_digits("۱۲۳۴۵۶۷۸۹۰") == "1234567890"
    assert only_digits("٠١٢٣٤٥٦٧٨٩") == "0123456789"
    assert only_digits("12-345 678") == "12345678"


def test_national_code_parse_and_checksum():
    assert parse_national_code("۱۲۳-۴۵۶۷۸۹-۰") == "1234567890"
    assert parse_national_code("001-234567-9") == "0012345679"
    assert parse_national_code("0012345679") == "0012345679"
    assert national_code_valid("0012345679")
    assert not national_code_valid("0012345678")      # last digit wrong
    assert not national_code_valid("1111111111")      # repeated digits are not valid
    assert format_national_code("0012345679") == "001-234567-9"


def test_jalali_parsing_and_conversion():
    assert parse_jalali("۱۳۶۵/۰۱/۱۵") == (1365, 1, 15)
    assert parse_jalali("1365-01-15") == (1365, 1, 15)
    assert parse_jalali("9999/99/99") is None
    assert parse_jalali("1365/12/30") is None          # Esfand has 29 days (non-leap)
    assert jalali_to_iso(1365, 1, 15) == "1986-04-04"  # Nowruz 1365 = 1986-03-21
    assert format_jalali(1365, 1, 5) == "1365/01/05"
    assert digits_as_date("13650115") == (1365, 1, 15)


def test_long_number_segments():
    r = split_long_number("123456789-12-345-67890")
    assert r["digits"] == "1234567891234567890"
    assert r["segments"]["seg1"] == "123456789"
    assert r["segments"]["seg4"] == "67890"
    assert len(r["digits"]) == 19
    assert split_long_number("123-4") is None
