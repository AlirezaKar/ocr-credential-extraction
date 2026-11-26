"""Extractor-level tests on synthetic contexts (numeric fields are redacted in the real template)."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

import numpy as np, pytest
from dococr.config import field_maps
from dococr.ocr.engine import OcrNode
from dococr.extractors.base import ExtractionContext
from dococr.extractors.national_id.old_front import NationalIdOldFront
from dococr.extractors.national_id.old_back import NationalIdOldBack
from dococr.extractors import national_id as _pkg


def N(t, x1, y1, x2, y2, s=0.9):
    return OcrNode(text=t, score=s, box=(x1, y1, x2, y2))


def ctx(nodes, face, w=1400, h=880, portrait=True):
    fm = field_maps()["national_id"]["old"][face]
    img = np.full((h, w, 3), 235, np.uint8)
    visual = {"portrait": {"present": portrait,
                           "best": {"rel_bbox": [0.08, 0.3, 0.2, 0.3], "side": "left"},
                           "boxes": []},
              "barcode": {"present": True, "text": None}}
    return ExtractionContext(img=img, img_bin=img, nodes=nodes, doc_type="national_id",
                             design="old", face=face, field_map=fm, visual=visual,
                             read_roi=lambda *a, **k: [])


FRONT = [N("کارت شناسائي ملی", 850, 80, 1150, 150),
         N("شماره ملی", 997, 186, 1145, 231), N("۰۰۱-۲۳۴۵۶۷-۹", 700, 190, 960, 228),
         N("نام", 1090, 282, 1141, 319), N("کامبیز", 867, 268, 970, 333),
         N("نام خانوادگی", 1007, 362, 1138, 398), N("هجیر", 850, 355, 970, 400),
         N("تاریخ تولد", 1025, 442, 1140, 482), N("۱۳۶۵/۰۱/۱۵", 700, 445, 980, 480),
         N("شماره شناسنامه", 976, 526, 1137, 553), N("۱۲۳۴۵", 700, 525, 950, 556),
         N("نام پدر", 1049, 600, 1143, 644), N("پرویز", 882, 605, 970, 651)]


def test_front_extracts_all_declared_fields():
    res = NationalIdOldFront().extract(ctx(FRONT, "front"))
    f = {k: v.value for k, v in res.fields.items()}
    assert f["first_name"] == "کامبیز"
    assert f["last_name"] == "هجیر"
    assert f["father_name"] == "پرویز"
    assert f["national_code"] == "0012345679"
    assert f["national_code_formatted"] == "001-234567-9"
    assert f["birth_date_jalali"] == "1365/01/15"
    assert f["birth_date_iso"] == "1986-04-04"
    assert f["birth_certificate_number"] == "12345"
    assert f["portrait"]["present"] is True
    assert res.fields["national_code"].validation == "pass"   # mod-11 verified


def test_bad_checksum_is_reported_not_hidden():
    nodes = [n for n in FRONT]
    nodes[2] = N("۰۰۱-۲۳۴۵۶۷-۸", 700, 190, 960, 228)          # wrong check digit
    res = NationalIdOldFront().extract(ctx(nodes, "front"))
    assert res.fields["national_code"].validation == "checksum_fail"
    assert res.fields["national_code"].warning == "W_FIELD_LOW_CONF"


def test_redacted_values_yield_null_not_garbage():
    """The reference template blacks out its numbers: the contract is null + warning."""
    nodes = [n for n in FRONT if not any(ch.isdigit() for ch in n.text)]
    res = NationalIdOldFront().extract(ctx(nodes, "front"))
    assert res.fields["national_code"].value is None
    assert res.fields["national_code"].warning == "W_FIELD_NOT_FOUND"
    assert res.fields["national_code"].validation == "not_found"


BACK = [N("این کارت تا تاریخ", 742, 494, 1009, 552), N("۱۳۹۵/۱۲/۲۹", 420, 495, 700, 548),
        N("اعتبار دارد", 226, 490, 404, 544), N("کد پستی", 560, 300, 660, 340),
        N("۱۹۹۸۷۶۵۴۳۲", 200, 305, 540, 345),
        N("۱۲۳۴۵۶۷۸۹-۱۲-۳۴۵-۶۷۸۹۰", 120, 760, 700, 800)]


def test_back_extracts_postal_inline_date_and_long_number():
    res = NationalIdOldBack().extract(ctx(BACK, "back", portrait=False))
    f = {k: v.value for k, v in res.fields.items()}
    assert f["postal_code"] == "1998765432"
    assert f["postal_code_formatted"] == "19987-65432"
    assert f["valid_until_jalali"] == "1395/12/29"
    assert f["valid_until_iso"] == "2017-03-19"   # 1395 is a leap year: 12/29
    assert f["long_number_digits"] == "1234567891234567890"
    assert f["long_number_segments"] == {"seg1": "123456789", "seg2": "12",
                                         "seg3": "345", "seg4": "67890"}
    assert f["barcode"] == {"present": True, "text": None}
