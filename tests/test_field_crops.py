import numpy as np

from dococr.field_crops import _crop_text, create_name_anchored_crops
from dococr.ocr.engine import OcrNode


def N(text, x1, y1, x2, y2, score=0.95):
    return OcrNode(text=text, box=(x1, y1, x2, y2), score=score)


def test_name_anchored_crops_measure_rows_write_images_and_json(tmp_path):
    frame = np.full((500, 1000, 3), 255, dtype=np.uint8)
    nodes = [
        N("شماره ملی", 730, 50, 890, 80), N("۰۰۱۲۳۴۵۶۷۹", 540, 50, 700, 80),
        N("نام", 760, 100, 820, 130), N("کامبیز", 610, 100, 720, 130),
        N("نام خانوادگی", 730, 150, 890, 180), N("هجیر", 610, 150, 700, 180),
        N("تاریخ تولد", 740, 200, 880, 230), N("۱۳۶۳/۰۶/۳۱", 540, 200, 700, 230),
        N("نام پدر", 760, 250, 870, 280), N("پرویز", 610, 250, 700, 280),
        N("پایان اعتبار", 730, 300, 890, 330), N("۱۴۰۶/۰۷/۲۴", 540, 300, 700, 330),
    ]

    # Crop OCR is independently supplied so this test does not initialise PaddleOCR.
    crop_reader = lambda _img: [N("نام", 200, 10, 250, 30), N("کامبیز", 40, 10, 160, 30)]
    result = create_name_anchored_crops(frame, nodes, tmp_path, read_crop=crop_reader)

    assert result["row_pitch_px"] == 50.0
    assert [field["field"] for field in result["fields"]] == [
        "national_code", "first_name", "last_name", "birth_date", "father_name", "expiry_date"
    ]
    assert result["fields"][1]["label_text"] == "نام"
    assert result["fields"][1]["value_text"] == "کامبیز"
    assert (tmp_path / "national_code.png").exists()
    assert (tmp_path / "first_name.png").exists()
    assert (tmp_path / "expiry_date.png").exists()
    assert (tmp_path / "field_crops.json").exists()


def test_crop_ocr_splits_a_merged_label_and_national_code():
    label, value = _crop_text([N("شماره ملی ۰۰۱۲۳۴۵۶۷۹", 0, 0, 300, 30)], ["شماره ملی"])
    assert label == "شماره ملی"
    assert value == "۰۰۱۲۳۴۵۶۷۹"
