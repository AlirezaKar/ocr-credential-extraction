"""Classifier decisions on synthetic node sets (no OCR engine needed)."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from dococr.ocr.engine import OcrNode
from dococr.classify.fusion import classify_card
from dococr.classify.visual import visual_features
import numpy as np

FRONT_NODES = [OcrNode("کارت شناسائي ملی", 0.9, (850, 80, 1150, 150)),
               OcrNode("شماره ملی", 0.9, (997, 186, 1145, 231)),
               OcrNode("نام خانوادگي", 0.83, (1007, 362, 1138, 398)),
               OcrNode("تاريخ تولد", 0.98, (1025, 442, 1140, 482)),
               OcrNode("شماره شناسنامي", 0.84, (976, 526, 1137, 553)),
               OcrNode("نام يدر", 0.85, (1049, 600, 1143, 644))]

BACK_NODES = [OcrNode("وزارت كشور", 0.94, (841, 135, 966, 166)),
              OcrNode("كد يستى", 0.89, (455, 290, 600, 330)),
              OcrNode("اين كارت تا تاريخ", 0.92, (742, 494, 1009, 552)),
              OcrNode("اعتبار دارد", 1.0, (226, 490, 404, 544)),
              OcrNode("تعير نشانى راسريعابه", 0.89, (393, 656, 602, 711))]


def _visual(portrait_present, side="left"):
    img = np.full((700, 1100, 3), 210, np.uint8)
    v = visual_features(img)
    v["portrait"] = {"present": portrait_present,
                     "boxes": [{"rel_bbox": [0.08, 0.3, 0.2, 0.3], "rel_area": 0.06, "side": side}] if portrait_present else [],
                     "best": {"rel_bbox": [0.08, 0.3, 0.2, 0.3], "rel_area": 0.06, "side": side} if portrait_present else None}
    v["chip_like"] = False
    return v


def test_front_is_national_id_old_front():
    c = classify_card(FRONT_NODES, _visual(True, "left"))
    assert (c["type"], c["design"], c["face"]) == ("national_id", "old", "front")
    assert c["confidence"]["face"] >= 0.9


def test_back_is_national_id_old_back():
    c = classify_card(BACK_NODES, _visual(False))
    assert (c["type"], c["design"], c["face"]) == ("national_id", "old", "back")


def test_portrait_on_the_right_means_new_design():
    """Without the old-design title text, the portrait side is the deciding signal."""
    nodes = [n for n in FRONT_NODES if "شناسائ" not in n.text]
    c = classify_card(nodes, _visual(True, "right"))
    assert c["type"] == "national_id" and c["design"] == "new"


def test_old_design_title_outweighs_portrait_side():
    """The printed title is stronger evidence than portrait placement."""
    c = classify_card(FRONT_NODES, _visual(True, "right"))
    assert c["design"] == "old"


def test_jalali_leap_years():
    from dococr.normalize.dates import is_leap_jalali, is_valid_jalali
    assert is_leap_jalali(1395) and is_leap_jalali(1399) and is_leap_jalali(1403)
    assert not is_leap_jalali(1400)
    assert is_valid_jalali(1395, 12, 30)
    assert not is_valid_jalali(1400, 12, 30)


def test_evidence_is_always_explainable():
    c = classify_card(FRONT_NODES, _visual(True, "left"))
    assert c["evidence"] and all({"signal", "vote", "weight"} <= set(e) for e in c["evidence"])
