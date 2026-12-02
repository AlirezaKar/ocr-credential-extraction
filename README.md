# dococr — Iranian document OCR pipeline

Spec: [`spec.md`](spec.md). **Implemented so far: `national_id` old design, front + back + classifier + quality gate + envelope.**

## Install

```bash
python -m pip install -r requirements.txt   # paddlepaddle 3.3.1 + paddleocr 3.7.0 + opencv
export PYTHONPATH=src                       # or: pip install -e .
```

First run downloads the two OCR models (mobile det + Arabic rec). They are cached under
`~/.paddlex/official_models/`; copy that into `models/` for offline deployment.

## Use

```bash
# full pipeline: one envelope JSON per image, one `results[]` entry per detected side
python -m dococr.cli extract uploads/IMG_7274.jpeg -o out/card.json --debug-dir out/debug

# classification only
python -m dococr.cli identify uploads/IMG_7274.jpeg

# bypass classification (standalone extractor behaviour, spec §11.4)
python -m dococr.cli extract scan.jpg --force national_id:old:front --no-quality-gate

# batch a folder
python -m dococr.cli batch ./in -o ./out

# list registered extractors
python -m dococr.cli extractors
```

Exit codes: `0` ok · `2` retake-required/partial · from `main()`.

## Browser crop-adjustment UI

An optional web interface provides a pre-crop step before the existing name-anchored field splitter. The browser uses the supplied `card.ts` detector/warp/orientation logic, lets the user zoom and scroll the source image to reach all four draggable corners, adjust fine rotation or rotate by 90°/180°, and previews the rectified result with the portrait on the left. Multiple uploads can be selected individually, discarded one at a time, or cleared together. On confirmation, the already-rectified image is passed to `crop_rectified_card()` (the existing six-field splitter); each resulting crop is read with the EasyOCR-based logic adapted from the supplied `text.py`. The structured result is saved to `output/web/<job-id>/result.json` and is downloadable from the page.

### Windows

Install Python (including the project's OCR dependencies) and Node.js/npm. From the repository folder, set up the Python environment once:

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[web]"
```

Then start the complete browser app (frontend and backend together):

```bat
start_app.bat
```

Alternatively, run `cli.cmd web`. The first run installs the npm build tools and bundles the UI automatically. Open **http://localhost:8000**. Leave the command window running while you use the app; press Ctrl+C there to stop it. The existing command-line interface remains available with `cli.cmd` (or `cli.cmd cli`).

### macOS / Linux

```bash
python -m pip install -e '.[web]'
npm install
npm run build:web
python -m dococr.webapp
# open http://localhost:8000
```

Uploaded images and OCR artifacts stay under `output/web/` (ignored by git). The browser bundle is built from `web/src/card.ts` and `web/src/app.ts`.

## What the envelope looks like

```jsonc
{
  "schema_version": "1.1.0",
  "document_group_id": "a43a66d1fec2",
  "status": "ok",
  "results": [
    {
      "index": 0,
      "status": "ok",
      "document": {"type": "national_id", "type_fa": "کارت ملی", "design": "old",
                   "face": "front", "complete": true, "pair_id": "a43a66d1fec2-01"},
      "classification": {"confidence": {"type": 1.0, "design": 1.0, "face": 1.0},
                         "evidence": [ {"signal": "text.national_id.strong", "value": "شماره ملی",
                                        "vote": "national_id", "weight": 1.0}, ... ]},
      "quality": {"passed": true, "metrics": {"short_side_px": 437, "blur_var": 631.8, ...}},
      "fields": {
        "first_name": {"value": "کامبیز", "raw": "كامبيز", "confidence": 0.99,
                       "source": {"bbox": [..], "rel_bbox": [..], "ocr_text": "كامبيز"},
                       "normalized": true, "validation": "pass"},
        "national_code": {"value": null, "validation": "not_found", "warning": "W_FIELD_NOT_FOUND"}
      },
      "validation": {"passed": true, "checks": [...], "errors": [], "warnings": []}
    }
  ]
}
```

Field contract: `value` (canonical Persian) · `value_ascii` (same value, ASCII digits, when it has
digits) · `raw` (as recognised, **never** transliterated) · `confidence` · `source` (bbox +
relative bbox + OCR text) · `validation` (`pass` / `checksum_fail` / `format_mismatch` /
`low_confidence` / `not_found`) · `warning`.

### Output canonical form (app-wide)

Every stored value is Persian-script regardless of what the document printed:

| Input on the document | Stored `value` |
|---|---|
| `0012345679`, `٠٠١٢٣٤٥٦٧٩`, `۰۰۱۲۳۴۵۶۷۹` | `۰۰۱۲۳۴۵۶۷۹` |
| `1365/01/15` | `۱۳۶۵/۰۱/۱۵` |
| `كامبيز` (Arabic ك/ي) | `کامبیز` |
| `1998765432` | `۱۹۹۸۷۶۵۴۳۲` |

Preserved as ASCII by design: `*_iso` dates, `mrz_*`, `*_latin`, hashes, ids, and all
codes/enums. Policy lives in `config/output.yaml`; enforced at one choke point
(`Field.to_dict()`), so new extractors inherit it automatically. Every envelope carries an
`output_policy` block stating the convention.

## Fields implemented

**national_id / old / front** — `national_code` (+`_formatted`), `first_name`, `last_name`,
`birth_date_jalali`, `birth_date_iso`, `birth_certificate_number`, `father_name`,
`portrait{present,bbox}`, `red_serial`.

**national_id / old / back** — `postal_code` (+`_formatted`), `valid_until_jalali`,
`valid_until_iso`, `long_number_raw`/`_digits`/`_segments`, `barcode{present,text}`.

## Design decisions that were measured, not assumed

| Decision | Why |
|---|---|
| `PP-OCRv5_mobile_det` + `arabic_PP-OCRv5_mobile_rec` | server det OOM-kills a 2 GB container; `lang='fa'` does not exist |
| `enable_mkldnn=False` | oneDNN path raises on this CPU; without it every prediction fails |
| enhancement = **bilateral only** | CLAHE+unsharp amplify the guilloche pattern: 14 OCR nodes → 6, 6/6 labels → 1/6 |
| canonical width 1400 px (not 1000) | small Persian labels need the pixels |
| Arabic→Persian codepoint mapping (`ك→ک`,`ي/ى→ی`,`ة→ه`,`ئ→ی`) | labels only match after this; without it the classifier scores 0.24 |
| multi-side envelope | the owner's capture contains front+back in one photo |

## Tests

```bash
python -m pytest tests -q          # 32 tests, no OCR engine needed
```
