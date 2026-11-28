"""Unit tests for driving_license (new design, front & back) and cross-side validation."""
import numpy as np
from dococr.ocr.engine import OcrNode
from dococr.extractors.base import ExtractionContext
from dococr.extractors.driving_license import DrivingLicenseNewFront, DrivingLicenseNewBack
from dococr.config import field_maps
from dococr.validate.rules import validate_driving_license_pair


def N(text, x1, y1, x2, y2, score=0.95):
    return OcrNode(text=text, box=(x1, y1, x2, y2), score=score)


def ctx(nodes, face, img=None):
    if img is None:
        img = np.full((880, 1400, 3), 255, dtype=np.uint8)
    fm = field_maps()["driving_license"]["new"][face]
    return ExtractionContext(
        img=img, img_bin=img, nodes=nodes, doc_type="driving_license",
        design="new", face=face, field_map=fm,
        visual={"portrait": {"present": face == "front", "boxes": [], "best": None}},
        read_roi=lambda *a, **k: [],
    )


def test_driving_license_new_front_numbered_order():
    nodes = [
        N("۱- علی رضایی", 100, 180, 500, 220),
        N("ALI REZAEI", 100, 230, 450, 260),
        N("۲- ۰۰۱۲۳۴۵۶۷۹", 100, 300, 450, 340),
        N("۳- ۱۳۷۰/۰۳/۱۵", 100, 380, 450, 420),
        N("۴- ۹۸۷۶۵۴۳۲۱۰", 100, 460, 450, 500),
        N("۵- ۱۴۰۱/۰۵/۱۰", 100, 540, 450, 580),
        N("۶- ۱۴۰۶/۰۵/۱۰", 100, 620, 450, 660),
        N("۱۲۳۴۵۶۷۸۹۰۱", 900, 650, 1200, 690),
    ]
    f = DrivingLicenseNewFront().extract(ctx(nodes, "front")).to_dict()
    assert f["full_name"]["value"] == "علی رضایی"
    assert f["full_name_en"]["value"] == "ALI REZAEI"
    assert f["national_code"]["value_ascii"] == "0012345679"
    assert f["national_code"]["validation"] == "pass"
    assert f["birth_date_jalali"]["value_ascii"] == "1370/03/15"
    assert f["birth_date_iso"]["value"] == "1991-06-05"
    assert f["license_number"]["value_ascii"] == "9876543210"
    assert f["issue_date_jalali"]["value_ascii"] == "1401/05/10"
    assert f["expiry_date_jalali"]["value_ascii"] == "1406/05/10"
    assert f["temp"]["value_ascii"] == "12345678901"


def test_driving_license_new_back_and_cross_validation():
    img = np.full((880, 1400, 3), 255, dtype=np.uint8)
    # Fill 3rd column for row 1 (y ~ 320) in license_types_table ROI [0.20..0.80, 0.28..0.78]
    # col3_x1 = 280 + 0.66*(1120-280) = 834, x2 = 1120
    img[308:332, 850:1080] = 0

    back_nodes = [
        N("۱- نام و نام خانوادگی", 800, 80, 1200, 110),
        N("۲- کد ملی", 800, 115, 1200, 145),
        N("۳- تاریخ تولد", 800, 150, 1200, 180),
        N("۴- شماره گواهینامه", 800, 185, 1200, 215),
        N("۵- تاریخ صدور", 800, 220, 1200, 250),
        N("۶- تاریخ انقضا", 800, 255, 1200, 285),
        N("پایه سوم", 350, 310, 500, 330),
        N("گروه خونی", 900, 720, 1100, 750),
        N("O+", 700, 720, 800, 750),
        N("محدودیت های رانندگی", 850, 770, 1150, 800),
        N("۱", 720, 770, 760, 800),
    ]
    back_res = DrivingLicenseNewBack().extract(ctx(back_nodes, "back", img=img))
    bf = back_res.to_dict()
    assert bf["blood_group"]["value"] == "O+"
    assert bf["driving_restrictions"]["value_ascii"] == "1"
    assert "پایه سوم" in bf["license_types"]["value"]

    front_nodes = [
        N("۱- علی رضایی", 100, 180, 500, 220),
        N("۲- ۰۰۱۲۳۴۵۶۷۹", 100, 300, 450, 340),
        N("۳- ۱۳۷۰/۰۳/۱۵", 100, 380, 450, 420),
        N("۴- ۹۸۷۶۵۴۳۲۱۰", 100, 460, 450, 500),
        N("۵- ۱۴۰۱/۰۵/۱۰", 100, 540, 450, 580),
        N("۶- ۱۴۰۶/۰۵/۱۰", 100, 620, 450, 660),
    ]
    front_res = DrivingLicenseNewFront().extract(ctx(front_nodes, "front")).to_dict()
    rep = validate_driving_license_pair(front_res, back_res.debug)
    assert rep.passed is True
    assert len(rep.checks) == 6
    assert all(c["result"] == "pass" for c in rep.checks)
