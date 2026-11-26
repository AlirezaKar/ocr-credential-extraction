"""Canonical output form: Persian letters + Persian digits everywhere (owner rule)."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

import numpy as np
from dococr.normalize.script import to_canonical, to_ascii_canonical, is_ascii_preserved
from dococr.extractors.base import Field
from dococr.extractors.national_id.old_front import NationalIdOldFront
from dococr.extractors.national_id.old_back import NationalIdOldBack
from dococr.config import field_maps
from dococr.ocr.engine import OcrNode
from dococr.extractors.base import ExtractionContext
from dococr.envelope import envelope
from dococr.validate.rules import validate_fields

PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"


# ---------------------------------------------------------------- primitive
def test_english_and_arabic_digits_become_persian():
    assert to_canonical("1234567890") == "۱۲۳۴۵۶۷۸۹۰"
    assert to_canonical("٠١٢٣٤٥٦٧٨٩") == "۰۱۲۳۴۵۶۷۸۹"
    assert to_canonical("۱۲۳") == "۱۲۳"
    assert to_canonical("1365/01/15") == "۱۳۶۵/۰۱/۱۵"
    assert to_canonical("001-234567-9") == "۰۰۱-۲۳۴۵۶۷-۹"


def test_arabic_letters_become_persian_letters():
    assert to_canonical("كامبيز") == "کامبیز"
    assert to_canonical("تاريخ تولد") == "تاریخ تولد"
    assert to_canonical("شمارة ملى") == "شماره ملی"
    assert to_canonical("شناسائي") == "شناسایی"
    # mixed script in one value
    assert to_canonical("كارته 206 در تاريخ 1400") == "کارته ۲۰۶ در تاریخ ۱۴۰۰"


def test_every_persian_digit_is_used():
    out = to_canonical("0123456789")
    assert out == PERSIAN_DIGITS and all("۰" <= c <= "۹" for c in out)


def test_ascii_canonical_roundtrip_for_machines():
    assert to_ascii_canonical("۱۳۶۵/۰۱/۱۵") == "1365/01/15"
    assert to_ascii_canonical("كارت ۱۲۳") == "کارت 123"


def test_technical_keys_are_preserved():
    for k in ("birth_date_iso", "valid_until_iso", "mrz_line1", "file_hash_sha256",
              "surname_latin", "document_group_id"):
        assert is_ascii_preserved(k), k
    for k in ("national_code", "birth_date_jalali", "postal_code"):
        assert not is_ascii_preserved(k), k


# ---------------------------------------------------------------- field level
def test_field_value_persian_raw_untouched_ascii_companion_added():
    f = Field(value="1365/01/15", raw="1365/01/15", confidence=0.9, validation="pass")
    d = f.to_dict("birth_date_jalali")
    assert d["value"] == "۱۳۶۵/۰۱/۱۵"
    assert d["raw"] == "1365/01/15"            # provenance is never transliterated
    assert d["value_ascii"] == "1365/01/15"


def test_iso_key_stays_ascii_and_gets_no_companion():
    f = Field(value="1986-04-04", validation="pass")
    d = f.to_dict("birth_date_iso")
    assert d["value"] == "1986-04-04"
    assert "value_ascii" not in d


def test_nested_dict_values_are_canonicalised():
    f = Field(value={"seg1": "123456789", "seg2": "12"})
    d = f.to_dict("long_number_segments")
    assert d["value"] == {"seg1": "۱۲۳۴۵۶۷۸۹", "seg2": "۱۲"}
    assert d["value_ascii"] == {"seg1": "123456789", "seg2": "12"}


def test_text_without_digits_gets_no_ascii_companion():
    d = Field(value="کامبیز").to_dict("first_name")
    assert d["value"] == "کامبیز" and "value_ascii" not in d


# ---------------------------------------------------------------- end to end
def _ctx(nodes, face):
    fm = field_maps()["national_id"]["old"][face]
    img = np.full((880, 1400, 3), 235, np.uint8)
    return ExtractionContext(img=img, img_bin=img, nodes=nodes, doc_type="national_id",
                             design="old", face=face, field_map=fm,
                             visual={"portrait": {"present": face == "front",
                                                  "best": {"rel_bbox": [0.08, 0.3, 0.2, 0.3], "side": "left"},
                                                  "boxes": []},
                                     "barcode": {"present": False, "text": None}},
                             read_roi=lambda *a, **k: [])


N = lambda t, x1, y1, x2, y2: OcrNode(text=t, score=0.9, box=(x1, y1, x2, y2))

FRONT = [N("شماره ملی", 997, 186, 1145, 231), N("001-234567-9", 700, 190, 960, 228),
         N("نام", 1090, 282, 1141, 319), N("كامبيز", 867, 268, 970, 333),
         N("تاریخ تولد", 1025, 442, 1140, 482), N("1365/01/15", 700, 445, 980, 480),
         N("شماره شناسنامه", 976, 526, 1137, 553), N("12345", 700, 525, 950, 556)]


def test_extracted_json_is_fully_persian():
    out = NationalIdOldFront().extract(_ctx(FRONT, "front")).to_dict()
    # national_code = bare 10 digits by contract (§7.1.1); the dashed form is its own key
    assert out["national_code"]["value"] == "۰۰۱۲۳۴۵۶۷۹"
    assert out["national_code"]["value_ascii"] == "0012345679"
    assert out["national_code_formatted"]["value"] == "۰۰۱-۲۳۴۵۶۷-۹"
    assert out["national_code_formatted"]["value_ascii"] == "001-234567-9"
    assert out["birth_date_jalali"]["value"] == "۱۳۶۵/۰۱/۱۵"
    assert out["birth_date_iso"]["value"] == "1986-04-04"     # technical key
    assert out["birth_certificate_number"]["value"] == "۱۲۳۴۵"
    assert out["first_name"]["value"] == "کامبیز"
    # every stored string is Persian-script except the documented technical keys
    for k, f in out.items():
        if not isinstance(f, dict) or not isinstance(f.get("value"), str):
            continue
        if is_ascii_preserved(k):
            continue
        assert not any(c in f["value"] for c in "0123456789"), (k, f["value"])


def test_validation_still_passes_on_persian_values():
    out = NationalIdOldFront().extract(_ctx(FRONT, "front")).to_dict()
    rep = validate_fields(out, "national_id", "front")
    assert rep.passed, rep.to_dict()
    checks = {c["field"]: c["result"] for c in rep.checks}
    assert checks["national_code"] == "pass"
    assert checks["birth_date_jalali"] == "pass"


BACK = [N("کد پستی", 560, 300, 660, 340), N("1998765432", 200, 305, 540, 345),
        N("این کارت تا تاریخ", 742, 494, 1009, 552), N("1395/12/29", 420, 495, 700, 548),
        N("اعتبار دارد", 226, 490, 404, 544),
        N("123456789-12-345-67890", 120, 760, 700, 800)]


def test_back_json_is_persian_with_ascii_companions():
    out = NationalIdOldBack().extract(_ctx(BACK, "back")).to_dict()
    assert out["postal_code"]["value"] == "۱۹۹۸۷۶۵۴۳۲"
    assert out["postal_code_formatted"]["value"] == "۱۹۹۸۷-۶۵۴۳۲"
    assert out["valid_until_jalali"]["value"] == "۱۳۹۵/۱۲/۲۹"
    assert out["valid_until_iso"]["value"] == "2017-03-19"
    assert out["long_number_segments"]["value"]["seg4"] == "۶۷۸۹۰"
    assert out["long_number_segments"]["value_ascii"]["seg4"] == "67890"


def test_envelope_declares_the_policy():
    env = envelope({"file_name": "x.jpg"}, [])
    assert env["output_policy"]["canonical_script"] == "fa"
    assert env["output_policy"]["raw_untouched"] is True
