"""Label->value pairing on synthetic OCR nodes shaped like the real front/back."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from dococr.ocr.engine import OcrNode
from dococr.ocr.regions import find_label, value_left_of, find_inline


def N(text, x1, y1, x2, y2, score=0.9):
    return OcrNode(text=text, score=score, box=(x1, y1, x2, y2))


# geometry mirrors the reference card: labels at the right edge, values to their left
FRONT = [
    N("کارت شناسائی ملی", 850, 80, 1150, 150),
    N("شماره ملی", 997, 186, 1145, 231),
    N("۱۲۳-۴۵۶۷۸۹-۰", 700, 190, 960, 228),
    N("نام", 1090, 282, 1141, 319),
    N("کامبیز", 867, 268, 970, 333),
    N("نام خانوادگی", 1007, 362, 1138, 398),
    N("هجیر", 850, 355, 970, 400),
    N("تاریخ تولد", 1025, 442, 1140, 482),
    N("۱۳۶۵/۰۱/۱۵", 700, 445, 980, 480),
    N("شماره شناسنامه", 976, 526, 1137, 553),
    N("۱۲۳۴۵", 700, 525, 950, 556),
    N("نام پدر", 1049, 600, 1143, 644),
    N("پرویز", 882, 605, 970, 651),
]


def test_exact_match_disambiguates_name_labels():
    """«نام» must not match «نام خانوادگی» / «نام پدر»."""
    n, score, kind = find_label(FRONT, ["نام"])
    assert n.text == "نام" and kind == "exact"
    n2, _, _ = find_label(FRONT, ["نام خانوادگی"])
    assert n2.text == "نام خانوادگی"
    n3, _, _ = find_label(FRONT, ["نام پدر"])
    assert n3.text == "نام پدر"


def test_values_pair_to_the_left_on_the_same_row():
    labels = {}
    for key, labs in {"national_code": ["شماره ملی"], "first_name": ["نام"],
                      "last_name": ["نام خانوادگی"], "father_name": ["نام پدر"]}.items():
        n, _, _ = find_label(FRONT, labs)
        labels[key] = n
    excl = list(labels.values()); exn = {n.norm for n in excl}
    got = {k: value_left_of(v, FRONT, exclude=excl, exclude_norms=exn).text for k, v in labels.items()}
    assert got == {"national_code": "۱۲۳-۴۵۶۷۸۹-۰", "first_name": "کامبیز",
                   "last_name": "هجیر", "father_name": "پرویز"}


def test_label_with_arabic_codepoints_still_matches():
    nodes = [N("شمارة ملى", 997, 186, 1145, 231), N("۱۲۳۴۵۶۷۸۹۰", 700, 190, 960, 228)]
    n, score, kind = find_label(nodes, ["شماره ملی"])
    assert n is not None and score > 0.8


BACK = [
    N("این کارت تا تاریخ", 742, 494, 1009, 552),
    N("۱۳۹۵/۱۲/۲۹", 420, 495, 700, 548),
    N("اعتبار دارد", 226, 490, 404, 544),
]


def test_inline_value_between_sentence_fragments():
    """«این کارت تا تاریخ» [VALUE] «اعتبار دارد» — value is not left/right of a label."""
    v = find_inline(BACK, "این کارت تا تاریخ", "اعتبار دارد")
    assert v is not None and v.text == "۱۳۹۵/۱۲/۲۹"
