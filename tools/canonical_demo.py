"""Build a fully-populated example envelope through the REAL pipeline code path.

The reference template has its digits redacted, so this feeds the same extractors a
synthetic OCR-node set (identical geometry) to show the canonical output form.
"""
from __future__ import annotations
import json, sys, pathlib
import numpy as np

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from dococr.ocr.engine import OcrNode
from dococr.extractors.base import ExtractionContext
from dococr.extractors.national_id.old_front import NationalIdOldFront
from dococr.extractors.national_id.old_back import NationalIdOldBack
from dococr.config import field_maps
from dococr.validate.rules import validate_fields
from dococr.envelope import envelope

N = lambda t, x1, y1, x2, y2: OcrNode(text=t, score=0.94, box=(x1, y1, x2, y2))

FRONT = [N("کارت شناسائی ملی", 850, 80, 1150, 150),
         N("شماره ملی", 997, 186, 1145, 231), N("001-234567-9", 700, 190, 960, 228),
         N("نام", 1090, 282, 1141, 319), N("كامبيز", 867, 268, 970, 333),
         N("نام خانوادگی", 1007, 362, 1138, 398), N("هجير", 850, 355, 970, 400),
         N("تاریخ تولد", 1025, 442, 1140, 482), N("1365/01/15", 700, 445, 980, 480),
         N("شماره شناسنامه", 976, 526, 1137, 553), N("12345", 700, 525, 950, 556),
         N("نام پدر", 1049, 600, 1143, 644), N("پرويز", 882, 605, 970, 651)]

BACK = [N("کد پستی", 560, 300, 660, 340), N("1998765432", 200, 305, 540, 345),
        N("این کارت تا تاریخ", 742, 494, 1009, 552), N("1395/12/29", 420, 495, 700, 548),
        N("اعتبار دارد", 226, 490, 404, 544),
        N("123456789-12-345-67890", 120, 760, 700, 800)]


def ctx(nodes, face):
    fm = field_maps()["national_id"]["old"][face]
    img = np.full((880, 1400, 3), 235, np.uint8)
    return ExtractionContext(img=img, img_bin=img, nodes=nodes, doc_type="national_id",
                             design="old", face=face, field_map=fm,
                             visual={"portrait": {"present": face == "front",
                                                  "best": {"rel_bbox": [0.083, 0.305, 0.254, 0.3655],
                                                           "side": "left"}, "boxes": []},
                                     "barcode": {"present": True, "text": None}},
                             read_roi=lambda *a, **k: [])


results = []
for i, (nodes, face, ext) in enumerate([(FRONT, "front", NationalIdOldFront()),
                                        (BACK, "back", NationalIdOldBack())]):
    fields = ext.extract(ctx(nodes, face)).to_dict()
    results.append({"index": i, "status": "ok",
                    "document": {"type": "national_id", "type_fa": "کارت ملی",
                                 "design": "old", "face": face,
                                 "complete": True, "pair_id": "demo-01"},
                    "fields": fields,
                    "validation": validate_fields(fields, "national_id", face).to_dict()})

env = envelope({"file_name": "synthetic_example.jpeg"}, results)
out = pathlib.Path("out/example_persian_output.json")
out.write_text(json.dumps(env, ensure_ascii=False, indent=2), encoding="utf-8")
print("wrote", out)
