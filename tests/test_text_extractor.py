from dococr import text_extractor


def test_national_id_field_is_normalized_to_persian_digits(monkeypatch, tmp_path):
    monkeypatch.setattr(
        text_extractor,
        "extract_info",
        lambda _path, crop_ratio: "شماره ملی : 0012345679\nNational ID: 0012345679",
    )
    result = text_extractor.extract_field(tmp_path / "national_code.png", "national_code")
    assert result["value"] == "۰۰۱۲۳۴۵۶۷۹"
    assert result["status"] == "ok"


def test_date_field_is_structured_and_name_keeps_persian_spacing(monkeypatch, tmp_path):
    reports = iter(("تاریخ : 1402/05/12\nDate: Year: 1402, Month: 05, Day: 12", "متن : علی رضا\nText: علی رضا"))
    monkeypatch.setattr(text_extractor, "extract_info", lambda _path, crop_ratio: next(reports))
    date = text_extractor.extract_field(tmp_path / "birth_date.png", "birth_date")
    name = text_extractor.extract_field(tmp_path / "first_name.png", "first_name")
    assert date["value"] == "۱۴۰۲/۰۵/۱۲"
    assert name["value"] == "علی رضا"
