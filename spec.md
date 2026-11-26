# Project Specification — Iranian Identity & Vehicle Document OCR Pipeline

**Status:** Draft v0.2 — specification only. **No code has been written yet.** Implementation begins only after explicit go-ahead.
**Date:** 2026-11-26
**Owner:** (user)
**Working title:** `dococr`

### Changelog

| Version | Change |
|---|---|
| v0.1 | Initial capture of Parts 1–6 as an implementable specification. |
| v0.2 | Owner decisions folded in (§14): templates supplied **per document type**, delivery is **CLI/batch for v1** (HTTP service deferred to v2), vehicle **make/model recognition is required in v1** (new §8.4), handwriting scope pending owner input (§14, D2). |
| v0.5 | **Canonical output form (§7.8)**: every value stored in the JSON is Persian-script — Persian digits `۰-۹` and Persian letters — regardless of what the document printed (English digits, Arabic-Indic digits, Arabic letter codepoints). `value_ascii` companion + `output_policy` block added; `raw` untouched. Applied app-wide via a single choke point. |
| v0.4 | **`national_id` old design implemented and running** (§13 M0-M3 for this slice). Measured results, adopted preprocessing, the honest-failure contract for the red serial, and the resolved bugs are recorded in §16. Unredacted + higher-resolution samples and the **new** design templates are now the blockers (§16.3). |
| v0.3 | **`national_id` old design confirmed** from the first real template (§7.1 rewritten with final field list + anchors). New requirement: **one image may contain several document sides** — the supplied template stacks front and back in one photo (§4.1, envelope `results[]`). OCR engine pinned to mobile det + Arabic rec on the 2 GB CPU target (§9.1). Quality finding: the template is ~180 DPI and field-redacted (§15.1). |

---

## 0. Reading guide

This document captures the full requirement set that has been handed over, restated as an implementable specification, plus the design decisions needed to make it buildable. Sections marked **[DECISION]** are engineering choices proposed by the spec author that the owner can veto. Sections marked **[TBD]** are blocked on input from the owner (template images, sample data, or answers to open questions in §14).

**Nothing in this document authorises coding.** The build order in §13 starts only once the owner says start.

---

## 1. Problem statement

Given a photograph (or scan) of **one side of one Iranian civil or vehicle document**, the system must:

1. Decide whether the image is *usable at all* (quality gate) — if not, reject it with a clear "retake and re-upload" error and stop.
2. Decide **which document type** it is (out of the supported set).
3. Decide **which design generation** it is (old design vs new design).
4. Decide **which face** it is (front vs back).
5. Decide, for vehicle documents only, the **vehicle category** (car / truck / motorcycle).
6. Run **only** the extractor dedicated to that exact (type, design, face) combination.
7. For vehicle documents, also resolve the **vehicle identity** — make, model and the three-category class (§8.4).
8. Emit a single **normalised JSON document** that is directly insertable into a backend database, with per-field provenance, confidence and validation results.

Everything above must be available as a **batch/CLI tool** (v1) with the core pipeline written so an HTTP service can wrap it later (v2), and must be **modular and standalone**: each (type × design × face) extractor is an independent module that can be executed directly on an image without going through the classifier.

---

## 2. Scope

### 2.1 Supported documents (v1)

| # | Code (internal) | Persian name | English gloss | Designs | Faces |
|---|---|---|---|---|---|
| 1 | `national_id` | کارت ملی | National ID card | old, new | front, back |
| 2 | `vehicle_registration_card` | کارت ماشین | Vehicle registration card ("کارت مشخصات خودرو") | old, new | front, back |
| 3 | `passport` | پاسپورت | Passport | old, new | front (data page), back |
| 4 | `military_service_card` | کارت پایان خدمت | Military service completion card | old, new | front, back |
| 5 | `vehicle_title_deed` | سند ماشین | Vehicle ownership title deed ("سند مالکیت خودرو") | old, new | front, back |
| 6 | `birth_certificate` | شناسنامه | Birth certificate | old, new | front, back |

*Design naming:* `old` = pre-smart-card / handwritten / booklet-era design; `new` = current smart-card / computerised design. Exact visual identity of "old" and "new" per document type will be fixed from the templates supplied by the owner (§14.2, Q-C).

*Faces:* `front` = the primary identity/data face; `back` = the secondary face (address data for ID card, technical data for vehicle cards, endorsements for passport, etc.). For booklets (`birth_certificate`, `passport`) "front/back" means the two page-sides actually containing the fields we extract — see §7.

### 2.2 Vehicle categories (vehicle documents only)

| Code | Persian | English |
|---|---|---|
| `car` | سواری | passenger car |
| `truck` | کامیون / باری | truck / goods vehicle |
| `motorcycle` | موتورسیکلت | motorcycle |

Only these three in v1. The category is a **sub-classification**, not a separate document type: it selects a field-subset profile inside the same extractor. Bus, tractor, trailer, etc. → classified as `unsupported_vehicle_category` (warning, extraction still attempted with the closest profile) — **[DECISION]**.

**Make/model recognition is in v1 scope** (owner decision D4, §14.1): on top of the printed `model_name`/`model_year` fields, the pipeline must report a resolved vehicle identity (e.g. «پراید ۱۳۱»، «پژو ۲۰۶»، «سمند LX»، «کامیون ون‌ت»). Design in §8.4.

### 2.3 Non-goals (v1)

- No forgery / tamper detection.
- No face matching, no photo extraction, no biometric output beyond "photo region detected".
- No handwritten-text recognition guarantee for old booklet designs (best-effort; explicitly warned in output) — scope being confirmed by the owner (D2, §14.2 Q-A).
- No training of new *document-detection* models — pretrained PaddleOCR models + classical CV. The **only** trained model allowed in v1 is the optional vehicle make/model visual classifier in §8.4, and it is gated on the owner supplying labelled vehicle images.
- No multi-page booklet assembly (see §7.6 for the v2 note).
- No PII retention policy / encryption at rest (caller's responsibility).
- No HTTP service in v1 (deferred to v2 per D3, §14).

---

## 3. Glossary of technical terms used below

- **PaddleOCR** — OCR engine used for text detection + recognition (§9).
- **Classifier** — the (type, design, face, vehicle-category) decision stage (§8), hybrid visual + textual.
- **Extractor** — the per-(type × design × face) field-extraction module (§7, §11).
- **Quality gate** — pass/fail check on input image before any OCR (§6.3).
- **Canonical frame** — the rectified, resized, orientation-fixed image the extractors operate on (§6.2).
- **Envelope** — the outer JSON object wrapping classification + fields + validation (§10).
- **Retake error** — terminal, user-facing failure requiring a new image (§6.4).

---

## 4. Architecture overview (Parts 1 & 5)

```
                ┌──────────────────────────────────────────────┐
 image file ──► │ 1. INGEST & LOAD                            │
                │    decode, EXIF-orient, colour space, DPI    │
                └───────────────┬──────────────────────────────┘
                                ▼
                ┌──────────────────────────────────────────────┐
                │ 2. QUALITY GATE  (§6.3)                     │
                │    resolution / blur / glare / coverage      │
                └──────┬────────────────────────────┬──────────┘
                   fail│                            │pass
                       ▼                            ▼
              ┌─────────────────┐   ┌────────────────────────────────┐
              │ RetakeError JSON│   │ 3. RECTIFY & ENHANCE (§6.2)    │
              │ (terminal)      │   │ quad detect → warp → deskew →  │
              └─────────────────┘   │ resize → CLAHE → denoise       │
                                    └───────────────┬────────────────┘
                                                    ▼
                        ┌───────────────────────────────────────────────┐
                        │ 4. CLASSIFIER (§8)                            │
                        │    a) visual features (Pillow+OpenCV)         │
                        │    b) text probe (PaddleOCR, cheap pass)      │
                        │    c) fusion scoring → type/design/face/veh   │
                        └───┬───────────────────────────────────────┬───┘
                     unsure │                                       │ confident
                            ▼                                       ▼
                 ┌────────────────────┐        ┌────────────────────────────────────┐
                 │ IdentificationError│        │ 5. EXTRACTOR DISPATCH (§11)        │
                 │ (features dumped)  │        │    <type>/<design>_<face>.py       │
                 └────────────────────┘        └───────────────┬────────────────────┘
                                                               ▼
                                        ┌──────────────────────────────────────────┐
                                        │ 6. OCR FIELD PASS (PaddleOCR, region   │
                                        │    anchored) → per-field candidates    │
                                        └───────────────┬──────────────────────────┘
                                                        ▼
                                        ┌──────────────────────────────────────────┐
                                        │ 7. NORMALISE + VALIDATE (§7.7)         │
                                        │ digits, dates, checksums, plate, VIN    │
                                        │ + vehicle identity (§8.4, vehicle docs) │
                                        └───────────────┬──────────────────────────┘
                                                        ▼
                                        ┌──────────────────────────────────────────┐
                                        │ 8. JSON ENVELOPE WRITER (§10)          │
                                        └──────────────────────────────────────────┘
```

Entry points (all thin wrappers over the same pipeline):

| Entry point | Purpose |
|---|---|
| `python -m dococr extract <img>` | full pipeline → envelope JSON (Part 4 main script) |
| `python -m dococr identify <img>` | classification only, no field extraction |
| `python -m dococr batch <dir> -o <dir>` | directory in → one JSON per image out |
| `python -m dococr.extractors.<type>.<design>_<face> <img>` | **standalone extractor run**, bypasses classifier (§11.4) |
| `dococr.process(image_bytes) -> dict` | library call (for the backend) |
| `POST /extract` | optional FastAPI service (§12.3) |

### 4.1 One image may contain several document sides (confirmed 2026-11-26)

The first supplied template is a **single phone photo containing both the front and the back of the same card**, stacked vertically. This is the owner's normal capture mode, so it is a first-class case, not an edge case:

- `preprocess/detect.py` returns **N document quads** (not one), found by contour analysis, filtered by area/aspect plausibility, de-duplicated by IoU, and ordered **top→bottom** (then left→right).
- Each quad is rectified and processed independently through quality → classify → extract.
- The envelope therefore carries **`results[]`** — one entry per detected side — instead of the single top-level `document`/`fields` of the v0.2 draft. A single-side image simply yields `results` with one entry, so callers have one shape to handle.
- Sides that classify to the same `(type, design)` and are complementary (one front, one back) are linked: `results[i].pair_id` is set and `document.complete = true` (both sides present). Missing back ⇒ `W_SIDE_MISSING`.
- Ordering is **geometric, not semantic**: result[0] is the topmost card, which is *not* guaranteed to be the front. `face` is always decided by the classifier (`portrait_present` for this type), never by position.
- Batch mode still writes **one JSON per input image** (containing N results).

---

## 5. Repository layout

```
dococr/
├── spec.md                      ← this file
├── README.md
├── pyproject.toml
├── requirements.txt
├── config/
│   ├── thresholds.yaml          ← every numeric threshold, tunable, no magic numbers in code
│   ├── canonical_sizes.yaml     ← target px per document type / face
│   ├── lexicon_fa.yaml          ← keyword lexicons per document type (textual classifier)
│   ├── classifier_weights.yaml  ← per-signal weights for the fusion stage (§8.2)
│   ├── visual_profiles/<type>.yaml ← colour/layout design discriminators (§8.1A)
│   ├── field_maps.yaml          ← Persian label → English JSON key per (type, design, face) + ROI fallbacks
│   ├── vehicle_catalogue.yaml   ← make/model taxonomy for §8.4 tier 1
│   ├── vin_wmi.yaml             ← WMI / model-year decoding table for §8.4 tier 2
│   └── vehicle_visual.yaml      ← §8.4 tier 3 model path, enabled flag, thresholds
├── models/                      ← PaddleOCR det/rec/cls weights (vendored, no download at runtime)
│   └── vehicle_classifier/      ← optional ONNX make/model classifier (§8.4 tier 3)
├── src/dococr/
│   ├── __init__.py
│   ├── cli.py
│   ├── pipeline.py              ← orchestrator = "main script" (Part 4)
│   ├── envelope.py              ← envelope construction + schema version
│   ├── errors.py                ← error taxonomy (§6.4)
│   ├── io/
│   │   ├── loader.py
│   │   └── writer.py
│   ├── preprocess/
│   │   ├── quality.py           ← resolution / blur / glare / coverage
│   │   ├── rectify.py           ← quad detection, perspective warp, deskew
│   │   ├── enhance.py           ← CLAHE, denoise, sharpen, binarised twin
│   │   └── orient.py            ← 0/90/180/270 canonical orientation
│   ├── classify/
│   │   ├── visual.py            ← CV/Pillow feature extraction
│   │   ├── textual.py           ← lexicon + regex probe over OCR text
│   │   ├── fusion.py            ← scoring, thresholds, margin rule
│   │   └── labels.py            ← enums: DocumentType, Design, Face, VehicleCategory
│   ├── ocr/
│   │   ├── engine.py            ← lazy singleton PaddleOCR wrapper (§9)
│   │   ├── regions.py           ← label→value pairing, relative ROIs, reading order
│   │   └── textnorm.py          ← Persian/Arabic digit & letter normalisation (§7.7)
│   ├── extractors/
│   │   ├── base.py              ← Extractor ABC, ExtractionResult, registry decorator
│   │   ├── registry.py          ← (type, design, face) → class
│   │   ├── national_id/
│   │   │   ├── old_front.py
│   │   │   ├── old_back.py
│   │   │   ├── new_front.py
│   │   │   └── new_back.py
│   │   ├── vehicle_registration_card/{old_front,old_back,new_front,new_back}.py
│   │   ├── passport/{old_front,old_back,new_front,new_back}.py
│   │   ├── military_service_card/{old_front,old_back,new_front,new_back}.py
│   │   ├── vehicle_title_deed/{old_front,old_back,new_front,new_back}.py
│   │   └── birth_certificate/{old_front,old_back,new_front,new_back}.py
│   ├── normalize/
│   │   ├── numbers.py           ← ۰-۹ / ٠-٩ → 0-9, thousand separators
│   │   ├── dates.py             ← Jalali ⇄ Gregorian, ISO output
│   │   ├── plate.py             ← Iranian plate canonicalisation
│   │   ├── ids.py               ← national code, VIN, engine no., passport no.
│   │   ├── names.py             ← ZWNJ strip, ك→ک, ي→ی, whitespace
│   │   └── vehicle_identity.py  ← catalogue matching + WMI decode (§8.4 tiers 1–2)
│   ├── vehicle/
│   │   ├── catalogue.py         ← taxonomy loader/matcher
│   │   ├── wmi.py               ← VIN WMI / model-year decode
│   │   └── visual_model.py      ← ONNX make/model classifier wrapper (§8.4 tier 3, optional)
│   ├── validate/
│   │   ├── checksums.py         ← national ID check digit, IBAN/شبا, etc.
│   │   └── rules.py             ← cross-field rules (§7.7)
│   └── schemas/
│       ├── envelope.schema.json
│       ├── national_id.json
│       ├── vehicle_registration_card.json
│       ├── passport.json
│       ├── military_service_card.json
│       ├── vehicle_title_deed.json
│       └── birth_certificate.json
├── tests/
│   ├── fixtures/                ← real/synthetic template images (owner-supplied)
│   ├── golden/                  ← expected JSON per fixture
│   └── unit/ , integration/
└── samples/                     ← example outputs for docs
```

**Rule:** all thresholds, canonical sizes, lexicons and Persian↔English label maps live in `config/*.yaml`. No numerics or Persian literals hard-coded inside logic modules. **[DECISION]**

---

## 6. Stage-by-stage behaviour

### 6.1 Ingest

- Accept: JPEG, PNG, WebP, TIFF, HEIC (via `pillow-heif`), PDF page (via `pdf2image`, first page; v1.1), and raw bytes from the API.
- Apply EXIF orientation, convert to RGB, keep original size/DPI in metadata.
- Cap processing resolution (long side ≤ 3000 px) to keep OCR time bounded; record downscale factor.

### 6.2 Rectification & enhancement (Part 5, step 1)

Ordered, idempotent, each step individually logged with its parameters into the envelope's `processing` block.

1. **Document quad detection** — Canny/Scharr + morphological closing → contour search → `cv2.approxPolyDP` 4-point candidate; validate by area ratio, convexity, aspect-ratio plausibility. If no quad is found, fall back to full frame and add warning `no_document_contour` (never a hard failure unless coverage check also fails).
2. **Perspective warp** — order corners TL/TR/BR/BL, warp to the canonical size for the *predicted* doc type. Chicken-and-egg (size depends on type) resolved as: warp to a **generic 1.58:1 card canvas** for the classifier pass, then re-warp to the exact canonical size once the type/design is known (§6.2.6).
3. **Orientation** — PAC/`orient.py` stage: candidate rotations 0/90/180/270; choose by aspect-ratio compatibility with the canonical frame, then confirmed by the cheap OCR pass text budget (count of valid Persian tokens / lexicon hits). Recorded as `rotation_applied`.
4. **Deskew** — fine rotation estimate via Hough lines on the text mask (`|θ| ≤ 15°`), rotate with `borderValue=white`.
5. **Resize** — long side ≥ `min_long_side` (config, default 1400 px) using `INTER_CUBIC`; never upscale beyond 2× unless resolution gate would otherwise fail.
6. **Enhancement** — CLAHE on the L channel, bilateral denoise, optional unsharp mask; produce **two derivatives**: `enhanced_rgb` (for visual classification & colour-sensitive fields) and `enhanced_bin` (adaptive/Otsu, for OCR on card designs with strong colour backgrounds). Extractor chooses which derivative per field region (`prefer: rgb|bin` in `field_maps.yaml`).
7. **Re-warp to canonical size** once classification is known (no re-run of quality gate).

### 6.3 Quality gate — what "not up to standard" means **[DECISION: thresholds in config]**

Evaluated on the original image, before rectification, and re-evaluated on the canonical frame.

| Check | Metric | Fail → retake | Warn only |
|---|---|---|---|
| Resolution | short side px | `< 480` | `< 720` |
| Blur | `var(Laplacian)` on grayscale | `< 60` | `< 120` |
| Motion blur proxy | directional gradient-ratio asymmetry | extreme | moderate |
| Glare / specular | fraction of pixels with L>250 in a blob ≥ 0.5% area | `> 8%` | `> 3%` |
| Exposure | mean L, clipped-pixel fraction | mean `<40` or `>225` | clipped `>10%` |
| Coverage | document quad area / frame area | `< 35%` (unless a clean crop was supplied) | `< 60%` |
| Occlusion | text-mask density in expected data zone | `< 20%` of expected | `< 50%` |

A *fail* on any single hard check, or on **2+** warn-level checks, terminates the run with a `RetakeRequired` error (§6.4). All measured metrics are always reported in `quality` in the envelope, even on success, so the backend can decide its own policy later.

### 6.4 Error taxonomy & messages

One exception hierarchy in `errors.py`; every error produces a machine-readable code **and** a Persian user-facing message (plus English for logs), and is serialised into the envelope with `status` ≠ `ok`.

| Code | HTTP (if API) | Persian message (user-facing) | Behaviour |
|---|---|---|---|
| `E_IMAGE_CORRUPT` | 422 | تصویر ارسالی قابل خواندن نیست. لطفاً تصویر را دوباره ارسال کنید. | terminal |
| `E_QUALITY_LOW_RES` | 422 | کیفیت تصویر پایین است. لطفاً با نور کافی و دوربین با کیفیت‌تر تصویر را دوباره ثبت کنید. | terminal |
| `E_QUALITY_BLUR` | 422 | تصویر تار است. لطفاً دوربین را ثابت نگه دارید و تصویر را دوباره ثبت کنید. | terminal |
| `E_QUALITY_GLARE` | 422 | بازتاب نور روی سند وجود دارد. لطفاً از زاویه‌ای دیگر و بدون نور مستقیم تصویر را دوباره ثبت کنید. | terminal |
| `E_QUALITY_COVERAGE` | 422 | سند در تصویر کامل مشخص نیست. لطفاً سند را داخل کادر و به‌طور کامل ثبت کنید. | terminal |
| `E_QUALITY_EXPOSURE` | 422 | نور تصویر نامناسب است. لطفاً تصویر را در روشنایی متعادل دوباره ثبت کنید. | terminal |
| `E_IDENTIFY_UNKNOWN` | 422 | نوع سند شناسایی نشد. لطفاً تصویر واضح‌تری از سند ارسال کنید. | terminal |
| `E_IDENTIFY_LOW_CONFIDENCE` | 422 | سند شناسایی شد اما اطمینان کافی وجود ندارد. لطفاً تصویر را با زاویه مستقیم دوباره ثبت کنید. | terminal |
| `E_IDENTIFY_FACE_AMBIGUOUS` | 422 | روی سند (پشت/رو) تشخیص داده نشد. لطفاً روی سند را جداگانه ارسال کنید. | terminal |
| `E_UNSUPPORTED_DOCUMENT` | 422 | این نوع سند در حال حاضر پشتیبانی نمی‌شود. | terminal |
| `E_UNSUPPORTED_DESIGN` | 422 | طراحی این سند در نسخه فعلی پشتیبانی نمی‌شود. | terminal |
| `W_FIELDS_PARTIAL` | 200 | — (warning) | continue, fields with `null` |
| `W_FIELD_LOW_CONF` | 200 | — (warning) | continue |
| `W_HANDWRITING` | 200 | — (warning) | continue |
| `W_NO_CONTOUR` | 200 | — (warning) | continue |
| `W_VEHICLE_CATEGORY_GUESSED` | 200 | — (warning) | continue |
| `W_MODEL_DISAGREEMENT` | 200 | — (warning) | continue, printed-text tier wins (§8.4) |
| `W_MODEL_UNRESOLVED` | 200 | — (warning) | continue, `vehicle_identity: null` |

### 6.5 Why "stop" is enforced early

On any terminal error the pipeline **does not run extractors** — no partial JSON is written to the DB path, and the writer emits only the envelope with `status: "needs_resubmission"`. Batch mode keeps going to the next file and reports a per-file summary; a non-zero exit code is returned only if `--strict` is set. **[DECISION]**

---

## 7. Field specification per document (§7.1–7.6 are `[TBD]`: exact field lists get finalised against the template images)

Common field object (every extracted value is wrapped, never a bare string):

```json
{
  "value": "0012345678",
  "raw": "۰۰۱۲۳۴۵۶۷۸",
  "confidence": 0.97,
  "source": { "page": 1, "bbox": [412, 288, 690, 318], "ocr_text": "شماره ملی: ۰۰۱۲۳۴۵۶۷۸" },
  "normalized": true,
  "validation": "pass"
}
```

`null` value ⇒ field not found; it still appears in the object with `"value": null, "warning": "W_FIELD_NOT_FOUND"`.

### 7.1 `national_id` (کارت ملی)

**Status: old design CONFIRMED** from the supplied template (`uploads/IMG_7274.jpeg`, 2026-11-26). New design still `[TBD]` — awaiting templates.

#### 7.1.1 Old design — FRONT (confirmed field list, owner-specified)

Layout as observed: title «کارت شناسائی ملی» top-right (red); emblem + «جمهوری اسلامی ایران» top-left; **portrait on the LEFT third**; six field rows on the right half, each `label:` at the far right with its **value printed to the LEFT of the label on the same baseline**; red serial under the portrait's lower-right.

| # | Persian label (as printed) | JSON key | Type / format | Anchor strategy | Validation |
|---|---|---|---|---|---|
| 1 | شماره ملی: | `national_code` | 10 digits, printed `xxx-xxxxxx-x` | label→value left; pattern `\d{3}-?\d{6}-?\d` | mod-11 check digit |
| 1b | — | `national_code_formatted` | `xxx-xxxxxx-x` | derived | — |
| 2 | نام: | `first_name` | Persian text | label→value left | in-Persian-letters |
| 3 | نام خانوادگی: | `last_name` | Persian text | label→value left | in-Persian-letters |
| 4 | تاریخ تولد: | `birth_date_jalali` + `birth_date_iso` | `YYYY/MM/DD` Jalali (+ ISO) | label→value left; date pattern | real Jalali date, `1350≤y≤current` |
| 5 | شماره شناسنامه: | `birth_certificate_number` | digits (usually 4–6), **string** | label→value left; digit-run | 1–10 digits |
| 6 | نام پدر: | `father_name` | Persian text | label→value left | in-Persian-letters |
| 7 | عکس (portrait) | `portrait.present` + `portrait.bbox` | bool + normalised box | face detection (Haar, min 12% of card width) | must be present on front |
| 8 | شماره قرمز (bottom-right of portrait) | `red_serial` | 8–10 digits, printed in **dark red** | ROI band + **red-HSV mask** → glyph segmentation → OCR | digit-count consistency; low-confidence if < expected |

Notes / hard-won details:
- **`شماره قرمز` is the hardest field on this design:** dark maroon digits over a brown ornament + blue guilloche, ~10 px tall at 180 DPI. Extraction = normalised ROI → HSV red mask (two hue bands) → morphological close → glyph components → 6× upscale on white → OCR. If the recovered digit count is inconsistent the value is emitted with `validation: "low_confidence"` and `W_FIELD_LOW_CONF` — **never padded or guessed**.
- The portrait is the **face discriminator** and must be reported as a field even though no biometric data is extracted.
- Label OCR is reliable on this design (measured: `شماره ملی`, `نام`, `نام خانوادگی`, `تاریخ تولد`, `شماره شناسنامه`, `نام پدر` all ≥0.7 confidence) **after** Arabic→Persian normalisation (`ك→ک`, `ي/ى→ی`, `ة→ه`); without it every label fails to match, so §7.7 rule 2 is mandatory, not cosmetic.
- Values sit left of labels, so the pairing rule for this design is `value_left_of(label)` with a same-row tolerance of ±60% of row height, bounded by the portrait's right edge.

#### 7.1.2 Old design — BACK (confirmed field list, owner-specified)

| # | Persian label (as printed) | JSON key | Type / format | Anchor strategy | Validation |
|---|---|---|---|---|---|
| 1 | کد پستی: | `postal_code` + `postal_code_formatted` | 10 digits, printed `xxxxx-xxxxx` | label→value left; fallback ROI + `\d{5}-?\d{5}` | 10 digits, leading digit ≠ 0 |
| 2 | این کارت تا تاریخ … اعتبار دارد | `valid_until_jalali` + `valid_until_iso` | `YYYY/MM/DD` Jalali (+ISO) | **inline anchor**: value sits *between* two text fragments («این کارت تا تاریخ» … «اعتبار دارد») → take the date-pattern node with vertical overlap | real Jalali date; ≥ issue year |
| 3 | شماره طولانی (bottom-left) | `long_number_raw`, `long_number_digits`, `long_number_segments{seg1..seg4}` | `xxxxxxxxx-xx-xxx-xxxxx` = **9-2-3-5** digits | ROI (bottom-left) → digit-run / dashed-group pattern | segment lengths must equal 9/2/3/5, else `validation: "format_mismatch"` |
| 4 | barcode (bottom-right, printed on this design) | `barcode.present` + `barcode.text` | bool + decoded string (if decodable) | `cv2.barcode.BarcodeDetector` / `pyzbar` on ROI | optional; undecodable ⇒ `present: true`, `text: null` |

Notes:
- The back carries **no portrait** and no six-row label column → combined with the front's portrait this gives a very reliable front/back split for this document type.
- `کد پستی` is printed in a small red serif and was **missed by OCR** on the first template (label not detected at all), which is why the ROI + pattern fallback is part of the spec, not an optimisation.
- The back's only long digit string is the long number, so a page-level `digit_run ≥ 14` scan is a safe last resort for it.

#### 7.1.3 New design (`کارت هوشمند ملی`) — `[TBD]`

To be finalised from new-design templates. Expected discriminators (to be verified): portrait on the **right**, visible **chip**, light/white substrate, title text «کارت هوشمند ملی» / «کارت ملی هوشمند», 16-digit card number. Provisional JSON keys are reserved in `config/field_maps.yaml` so the envelope shape stays stable.

### 7.2 `vehicle_registration_card` (کارت ماشین)

**front:** `plate_number_raw`, `plate_number_canonical`, `plate_series`, `plate_iran_code`, `vin`, `engine_number`, `vehicle_type_text`, `vehicle_category` (car/truck/motorcycle), `make` (resolved brand, e.g. `سایپا`/`ایران‌خودرو`), `model` (resolved model, e.g. `پراید ۱۳۱`), `model_confidence`, `model_method` (`text`|`visual`|`fused`), `model_year`, `model_name_printed`, `color`, `fuel_type`, `owner_name`, `owner_national_code`, `usage_type` (`نظام` / private-public), `issue_date`, `expiry_date`.
**back:** `owner_address`, `owner_postal_code`, `cylinder_count`, `engine_displacement_cc`, `power_hp`, `fuel_system`, `gearbox`, `axle_count`, `wheel_count`, `gross_weight_kg`, `payload_kg`, `dimensions`, `tire_size`, `seat_count`, `notes`.

Category profiles: for `motorcycle` — no `axle_count`/`payload_kg`/`seat_count>2` expectations, add `frame_number`; for `truck` — add `trailer_capacity_kg`, `cabin_type`, weight fields mandatory. Profile table lives in `config/field_maps.yaml`.

Validations: VIN = 17 chars `[A-HJ-NPR-Z0-9]`, plate regex, engine-number charset, `model_year` ∈ [1300..current Jalali], date ordering (`issue_date ≤ expiry_date`).

### 7.3 `passport` (پاسپورت)

**front (data page):** `passport_number`, `surname_fa`, `given_name_fa`, `surname_latin`, `given_name_latin`, `national_code`, `birth_date_jalali`/`_iso`, `birth_place`, `gender`, `issue_date`, `expiry_date`, `issue_office`, `mrz_line1`, `mrz_line2`.
**back:** `endorsement_texts[]`, `observations`, any second MRZ block.

Validations: MRZ check digits (per ICAO 9303: composite, DOB, expiry, personal-number), MRZ↔VFU field agreement (a mismatch is a high-severity `validation.error`), `expiry > issue`.

### 7.4 `military_service_card` (کارت پایان خدمت)

**front:** `first_name`, `last_name`, `father_name`, `national_code`, `birth_date_jalali`, `service_branch`, `rank`, `service_number`, `unit_name`, `start_date`, `end_date`, `issue_date`, `issue_office`, `serial_number`, `photo_present`.
**back:** `discharge_type`, `exemption_or_completion_status`, `remarks`, `validity`, `barcode_text`.

Validations: national code, `start_date ≤ end_date ≤ issue_date` sanity.

### 7.5 `vehicle_title_deed` (سند ماشین)

**front:** `plate_number_canonical`, `vin`, `engine_number`, `vehicle_type_text`, `vehicle_category`, `model_name`, `model_year`, `color`, `owner_name`, `owner_national_code`, `ownership_share` (سهم / sixths), `title_number`, `registration_office`, `issue_date`, `qr_or_barcode_text`.
**back:** `mortgage_or_lien_entries[]` (text blocks, `date`+`text`), `endorsements[]`, `notes`, `stamp_present`.

Validations: VIN, plate regex, share denominator handling (شش‌دانگ), date ordering.

### 7.6 `birth_certificate` (شناسنامه)

**front (page 1 — birth data):** `first_name`, `last_name`, `father_name`, `mother_name`, `national_code`, `birth_certificate_number`, `birth_date_jalali`/`_iso`, `birth_time`, `birth_place`, `gender`, `religion`, `issue_office`, `issue_date`, `serial_number`, `page_number`.
**back (page 2 — marriage / children):** `marriage_entries[]`, `children[]` (`{name, national_code, birth_date}`, best-effort), `notes`, `stamp_present`.

*Known risk:* the old handwritten `شناسنامه` uses cursive Persian handwriting that pretrained PaddleOCR models recognise poorly. Mitigation: (a) prefer printed/computerised designs for automated fields; (b) for old design, extract a restricted "high-value subset" (national code, certificate number, birth date, issue office) and mark everything else `W_HANDWRITING` with low confidence rather than guessing; (c) if the owner wants full handwritten support, that is a **separate model-training project (v2)** — flagged in §14.2, Q-A. **[DECISION: v1 restricted-subset behaviour]**

*Multi-page note (v2):* booklet documents have more than two pages; v1 treats the two supplied image sides as an independent pair. A `document_group_id` field in the envelope lets the backend later stitch pages of the same document.

### 7.8 Canonical output form — app-wide rule (owner requirement, 2026-11-26)

**Every value written to the JSON is Persian-script, no exceptions that the reader has to guess at.** A document may print `0012345679`, `١٢٣٤٥٦٧٨٩`, `۱۲۳۴۵۶۷۸۹` or print Arabic codepoints like `كامبيز`; the stored value is always `۰۰۱۲۳۴۵۶۷۹` / `کامبیز`.

| Layer | Rule |
|---|---|
| `value` | **Persian letters + Persian digits.** `0-9`→`۰-۹`, `٠-٩`→`۰-۹`, `ك→ک`, `ي`/`ى`→`ی`, `ة`→`ه`, `أ`/`إ`→`ا`, `ؤ`→`و`, `ئ`→`ی`, ZWNJ/tatweel/diacritics stripped. Applies to nested values too (e.g. `long_number_segments`). |
| `value_ascii` | Emitted alongside `value` **whenever the value contains digits** — same shape, ASCII digits, Persian letters. Lets a backend insert numbers without re-parsing Persian. Disabled by `output.include_ascii_companion: false`. |
| `raw` | **Never transliterated.** The OCR transcription, kept for audit/provenance — this is what makes the canonicalisation reversible and debuggable. |
| Explicitly ASCII-preserved keys | `*_iso` (ISO-8601 is ISO by definition), `mrz_*` (ICAO mandates Latin), `*_latin`, `*_sha256`, `document_group_id`, `pair_id`, `schema_version`, `pipeline_version`, `processed_at`, and every enum/code (`type`, `design`, `face`, `validation`, warning codes). Converting these would corrupt data, not standardise it. |
| Envelope | Carries an `output_policy` block so a consumer never has to infer the convention. |

**Where it is enforced:** exactly one choke point — `Field.to_dict()` in `extractors/base.py` calls `normalize/script.py::canonicalize_value()` using `config/output.yaml`. No extractor can bypass it, so a new document type added later inherits the rule automatically (this is why the rule lives at the output boundary rather than in each of the 24 modules). Validation and checksums read `value_ascii` / re-normalise to ASCII internally, so the storage form never breaks a checksum.

**Example (real extractor output, `out/example_persian_output.json`):**

```json
"national_code":           {"value": "۰۰۱۲۳۴۵۶۷۹",   "value_ascii": "0012345679",   "raw": "001-234567-9"},
"birth_date_jalali":       {"value": "۱۳۶۵/۰۱/۱۵",    "value_ascii": "1365/01/15"},
"birth_date_iso":          {"value": "1986-04-04"},
"postal_code_formatted":   {"value": "۱۹۹۸۷-۶۵۴۳۲",   "value_ascii": "19987-65432"},
"long_number_segments":    {"value": {"seg1": "۱۲۳۴۵۶۷۸۹", "seg4": "۶۷۸۹۰"},
                            "value_ascii": {"seg1": "123456789", "seg4": "67890"}},
"first_name":              {"value": "کامبیز", "raw": "كامبيز"}
```

### 7.7 Normalisation rules (applied by all extractors, in `normalize/`)

1. **Digits:** ASCII `0-9`, Arabic-Indic (`٠-٩` U+0660–U+0669) and Persian (`۰-۹` U+06F0–U+06F9) are all recognised, and then **stored in Persian form** (`۰-۹`) — see §7.8. `raw` is always kept exactly as recognised.
2. **Letters:** `ي`→`ی`, `ك`→`ک`, `ۀ/ة`→`ه`, Arabic-Indic punctuation → Persian equivalents, strip ZWNJ (`U+200C`) and tatweel (`U+0640`), collapse whitespace, strip leading/trailing `:.-`.
3. **Dates:** recognised as Jalali by default (all six document types are Jalali-printed); output both `*_jalali` (normalised `YYYY/MM/DD` with ASCII digits) and `*_iso` (Gregorian `YYYY-MM-DD`); month-name forms (`فروردین`…) supported. A Gregorian date on a passport stamp/visa is detected by year range and left as `*_iso` only.
4. **National code:** 10 digits, left-pad with zeros if 9 were read, validate mod-11 check digit; `validation: "checksum_fail"` (not fatal) on mismatch.
5. **Plate (vehicle docs):** parse `[2 digits][letter][3 digits][ایران][2 digits]` in either word order, output `plate_number_canonical = "12ب345-67"`, plus split `plate_series`, `plate_iran_code`. Handle Arabic letters used in plates (`ب، ج، د، س، ص، ط، ق، ل، م، ن، و، ه، ی`) and the `ایران` watermark token (frequently mis-OCRed — token match by fuzzy similarity).
6. **VIN / engine number:** uppercase, strip `O→0`? **No** — VIN forbids `I,O,Q`; if found, flag `validation: "vin_invalid_char"` and keep raw. Engine number: uppercase alnum, no ambiguity correction.
7. **Postal code:** 10 digits, reject leading `0` violations, format `1234567890`.
8. **Names:** keep Persian script; additionally emit Latin transliteration **only** where the document itself provides it (passport). Never machine-transliterate silently. **[DECISION]**
9. **Card/serial numbers:** preserve leading zeros; no numeric casting, stored as string always.
10. **Numbers with separators:** strip `,` `٬` `،` thousands separators; keep decimals with `.`.

---

## 8. The classifier (Parts 3, 4, 6 — `.` visual + textual hybrid)

### 8.1 Two independent evidence sources, one fused decision

**A. Visual evidence (`classify/visual.py`)** — Pillow + OpenCV, no ML training required:

- aspect ratio & absolute size of the detected quad (card 1.586 vs passport data page ~1.42 vs A5-ish deed vs booklet page);
- dominant colour palette / mean HSV in coarse 3×3 zones (the national ID new design, vehicle registration card colours, the green/blue title deed and the birth certificate booklet each have distinctive palettes) — compared against per-(type, design) reference profiles stored in `config/` (computed once from the owner's templates, stored as small JSON, not images);
- **structural layout signatures:** grid-line/table density (title deeds and registration cards are table-heavy; ID cards are not), presence of a portrait-photo rectangle in the expected corner (skin-tone blob + rectangular edge density), presence of a chip rectangle (smart cards), presence of an MRZ band (bottom 1–2 lines of dense monospaced high-frequency text, detectable by horizontal projection profile + char-pitch periodicity), barcode/QR presence (`pyzbar`/`cv2.QRCodeDetector`), stamp/emboss detection (circular blob energy), presence of a machine-printed vs handwritten text ratio;
- **design (old vs new) discriminators,** e.g. for `national_id`: smart-card substrate vs laminated paper (gloss/lamination edge + chip + size uniformity); for `passport`: MRZ font band + artwork style + page background pattern; for `birth_certificate`: handwritten cursive density vs printed grid; per-type discriminator lists go in `config/visual_profiles/<type>.yaml`. **[TBD: filled from templates]**

**B. Textual evidence (`classify/textual.py`)** — one cheap PaddleOCR pass on the canonical frame (det only + rec at low resolution, `use_angle_cls=True`, cached and reused by the extractor pass so we never OCR twice):

- **persian keyword lexicon per document type** (`config/lexicon_fa.yaml`), e.g. `national_id: ["کارت ملی", "شماره ملی", "کد ملی", "نام خانوادگی"]`, `birth_certificate: ["شناسنامه", "شماره شناسنامه", "محل صدور"]`, `passport: ["PASSPORT", "پاسپورت", "MRZ", "SURNAME"]`, `military_service_card: ["پایان خدمت", "کارت پایان خدمت", "درجه"]`, `vehicle_registration_card: ["کارت مشخصات خودرو", "شماره شاسی", "شماره موتور", "نظام"]`, `vehicle_title_deed: ["سند مالکیت", "شماره سند", "شش‌دانگ", "اداره ثبت"]`;
- fuzzy matching (Levenshtein ratio ≥ 0.82, plus normalisation of §7.7 first) because OCR of Persian labels is noisy;
- **pattern evidence:** MRZ regex `^[A-Z0-9<]{28,44}$` (×2 lines ⇒ `passport`), Iranian plate pattern ⇒ vehicle doc, 10-digit national code + 10-digit postal code ⇒ ID card back, `شش‌دانگ` ⇒ title deed;
- **front/back discrimination** uses asymmetric fields, e.g. `national_id` back has address+postal code and no photo; `vehicle_registration_card` back has weight/dimension table; `passport` back has no MRZ band or no portrait.

### 8.2 Fusion & decision rule (`classify/fusion.py`)

- Each evidence item contributes a **weighted vote** to a candidate triple `(type, design, face, vehicle_category?)`. Weights are config values, tuned on the owner's templates (a small `config/classifier_weights.yaml` with per-signal weights and per-type priors). The classifier is **explainable**: the envelope always contains `classification.evidence[]` with `{signal, value, vote, weight}` so a wrong decision is debuggable without re-running OCR.
- Decision = highest-scoring candidate subject to:
  - `score_top ≥ min_score` (default 0.60 of achievable mass) **and**
  - `score_top − score_second ≥ min_margin` (default 0.15) → otherwise `E_IDENTIFY_LOW_CONFIDENCE`.
- Face and design are re-scored **conditional on the chosen type** (separate weight tables per type), which removes cross-type ambiguity from contaminating face/design votes.
- Vehicle category is decided inside the `vehicle_*` branch by: plate-letter set + explicit text (`موتورسیکلت`، `کامیون`، `سواری`) + field presence (`شماره شاسی` for motorcycles, weight fields for trucks); fallback = `W_VEHICLE_CATEGORY_GUESSED` with `car` default.
- If `type` is decided but `face` is not, we resolve by *trying the cheaper signal first*: extractor field-hit test — run the front extractor and the back extractor in "probe mode" (only the 2–3 most discriminating labels per face), and take the one with more label hits; still ambiguous ⇒ `E_IDENTIFY_FACE_AMBIGUOUS`. **[DECISION]**
- Optional manual override: `--force type=new_front` short-circuits classification entirely (needed for the standalone extractor runs and for tests).

### 8.3 Confidence reporting

`classification.confidence` = fused score per dimension (`type`, `design`, `face`, `vehicle_category`) — always reported so the backend can gate on its own threshold.

### 8.4 Vehicle make/model recognition (v1 — owner decision D4)

The pipeline must report a **resolved vehicle identity**, not just the printed string. Three evidence tiers, fused; tiers 1–2 are pure v1 deliverables, tier 3 is the only trained model in the project and is **gated on data**.

**Tier 1 — Taxonomy matching on extracted text (always available).**
A curated catalogue `config/vehicle_catalogue.yaml` lists Iranian market vehicles as
`{ make, model, aliases[], category, year_range, plate_letter_hints[], vin_wmi[] }`, e.g.
`پراید` (aliases `پراید 111 / 131 / 132 / صبا`, `سایپا`), `پژو ۲۰۶ / ۴۰۵ / پارس / سمند / دنا / تیبا / ساینا / شاهین / کوییک / اچ‌سی‌کراس / آریسان`, motorcycles (`هوندا، پالس، آپاچی، دلیجان`), trucks (`ون‌ت، کاویان، بنز، ولوو، ایسوزو`). The extractor's printed `model_name`/`vehicle_type_text` plus `model_year`, plate-letter hints and VIN WMI are fuzzy-matched (Levenshtein ratio ≥ 0.85 after §7.7 normalisation) against this catalogue → `make`, `model`, `model_confidence`. Explicitly handles Persian numeral variants and product codes (`131`, `۲۰۶`, `۴۰۵`). Cheap, deterministic, explainable — this covers the common printed cases.

**Tier 2 — VIN/WMI decoding.** If a VIN is read, decode positions 1–3 (WMI) and 10 (model year) against `config/vin_wmi.yaml` (a small hand-maintained Iranian+global WMI table) → corroborates or overrides tier 1, with `model_method: "text"` and evidence recorded.

**Tier 3 — Visual make/model classifier (requires owner-supplied labelled images).**
- **Input:** in order of preference — (a) an **optional separate vehicle photo supplied alongside the document** (`dococr extract card.jpg --vehicle-photo car.jpg`), (b) the vehicle photo printed on the document (some registration cards/title deeds carry one), cropped via the existing rectified canvas. If neither exists, tier 3 is skipped silently.
- **Model:** transfer-learned `MobileNetV3-Small`/`EfficientNet-B0` head on a frozen backbone, ONNX-exported, run through `onnxruntime` (no new heavy runtime). **Legitimate fallback:** CLIP-style zero-shot similarity against a small embedding bank of per-model reference images, only if no labelled training set materialises.
- **Labels:** the same catalogue keys as tier 1, so the two tiers fuse rather than compete.
- **Data requirement (blocker):** ≥50–100 images per make/model class, ideally 2–3 angles per class, split train/val/test; classes with <20 images are merged into a coarse make-only class. **Owner must supply this dataset** (see §14.2, Q-B). Until then the code path exists, ships disabled (`config: vehicle_visual.enabled: false`), and reports `model_method: "text"`.
- **Evaluation:** top-1/top-3 accuracy per class + macro-F1, confusion matrix committed to `tests/reports/vehicle_model/`. Ship threshold: **top-1 ≥ 0.85, top-3 ≥ 0.95** on the owner's test split; below that the visual tier reports low confidence and tier 1 wins.

**Fusion & reporting.** `vehicle_identity` block in the envelope:

```json
"vehicle_identity": {
  "make": "سایپا", "model": "پراید ۱۳۱", "category": "car",
  "confidence": 0.88, "method": "fused",
  "evidence": [
    {"source": "ocr.model_name", "value": "پرايد 131", "match": "pride_131", "score": 0.91},
    {"source": "vin_wmi", "value": "ISK...", "match": "سایپا", "score": 0.70},
    {"source": "visual", "model": "mobilenetv3", "top3": [["پراید ۱۳۱", 0.77], ["پراید ۱۱۱", 0.15]], "score": 0.77}
  ],
  "alternatives": [{"model": "پراید ۱۱۱", "confidence": 0.15}],
  "warning": null
}
```
Disagreement between tiers beyond a config margin ⇒ `W_MODEL_DISAGREEMENT` and the printed-text tier wins (it is the document's own claim). Category (car/truck/motorcycle) is a **separate** decision (§8.2) and is never inferred from make/model alone.

---

## 9. OCR layer (`ocr/`)

- **Engine:** PaddleOCR (PP-OCR family), Persian/Arabic recognition model, det + rec + angle-cls; models **vendored** in `models/` so there is no network dependency at inference. Lazy singleton initialisation; `paddle` CPU by default, GPU if `use_gpu: true` in config.
- **Two passes per image, not three:** probe pass (low-res, used by the classifier) then field pass (full-res on the rectified canonical frame). Detections from the probe pass are reused for any region that does not change scale.
- **`ocr/regions.py` — field anchoring strategy, in priority order:**
  1. **Label→value pairing:** find the label text node (fuzzy match against the Persian label list in `field_maps.yaml`), then attach the nearest text node to its right (or below, if the line is vertical) within a configured distance/orientation window, using reading-order sort (top-to-bottom, right-to-left for Persian). This is the primary and most robust method.
  2. **Relative ROI fallback:** for designs where labels are unreliable (old handwritten forms), a per-(type, design, face) normalised ROI box (`[x1,y1,x2,y2]` in 0–1 of the canonical frame) is declared in `field_maps.yaml` and OCR'd directly.
  3. **Pattern scan:** last resort for self-validating fields — find any token matching the national-code / plate / VIN / MRZ regex anywhere in the page.
- **Multi-candidate selection:** if a field has several candidate values, prefer (a) ROI-consistent, (b) higher rec confidence, (c) passes checksum, (d) lexically closest to the expected charset. Record runner-up in `alternatives[]` when scores are within 0.1.
- **`ocr/textnorm.py`** implements §7.7 rules 1–2 and is applied before matching, never to `raw`.

### 9.2 Preprocessing A/B — measured, and it changed the design

Run on the first real template (front side), scoring `#OCR nodes` / `#labels found (of 6)` / `#name values correct (of 3)`:

| Variant | nodes | labels | values | prep time | verdict |
|---|---|---|---|---|---|
| CLAHE + unsharp (v0.2 draft default) | 6 | 1/6 | 0/3 | ~40 ms | **harmful** — amplifies the guilloche security pattern, destroys detection |
| CLAHE only, 1.4× | 6 | 0/6 | 0/3 | 35 ms | harmful |
| plain, 1.0× | 11 | 6/6 | 1/3 | 0 ms | misses thin values |
| fastNlMeans denoise, 1.4× | 14 | 6/6 | **3/3** | 1058 ms | good but slow, label text noisier |
| **bilateral denoise, 1.4× (adopted)** | **14** | **6/6** | **3/3** | **159 ms** | **best cost/quality** |

Consequences, now locked in config:
- `preprocess/enhance.py::enhance()` = **bilateral(7,45,45) only**; CLAHE/unsharp exist behind flags, default off.
- `canonical_sizes.yaml: national_id.width_px = 1400` (not 1000) — small Persian labels need the extra pixels.
- Value/label pairing is sensitive to missing nodes: with a weaker variant the `نام` row shifted and `first_name` was wrongly paired to the father's name (پرویز) instead of کامبیز. This is why the pairing keeps candidates and the exact-match-first rule.

### 9.1 Verified engine configuration (measured 2026-11-26, not guesswork)

| Setting | Value | Why |
|---|---|---|
| OCR version | PaddleOCR **3.7.0** / paddlepaddle **3.3.1** | latest that installs on Python 3.13 |
| Detection model | `PP-OCRv5_mobile_det` | **`PP-OCRv5_server_det` is not usable**: it exhausts a 2 GB container (process killed, exit 137) |
| Recognition model | `arabic_PP-OCRv5_mobile_rec` | Persian is served by the Arabic model; `lang='fa'` does not exist. Measured 0.83–0.98 on visible Persian labels |
| `enable_mkldnn` | **`False`** (mandatory) | oneDNN path raises `ConvertPirAttribute2RuntimeAttribute not support` on this CPU; without this flag *every* prediction fails |
| `use_doc_orientation_classify` / `use_doc_unwarping` / `use_textline_orientation` | `False` | we do our own rectification/orientation; the built-in stages cost memory and time |
| `text_det_limit_side_len` / type | `1280` / `max` | bounded memory + deterministic behaviour |
| Target footprint | ≤ 2 GB RAM, CPU-only, 2 cores | deployment constraint observed on the build host |

Engine is a **lazy process-wide singleton**; model files are cached under `models/` and loaded from there (no network at inference, §15.8). Measured end-to-end OCR on a full card: ~1.5–2.5 s on 2 cores.

---

## 10. Output JSON envelope

Every run (success or retake error) writes exactly one JSON object. Schema: `schemas/envelope.schema.json`, validated in tests.

**Shape (v0.3): top-level envelope + `results[]`** — one entry per detected document side (§4.1). Keys shown inside a result are exactly those of the v0.2 single-document draft.

```json
{
  "schema_version": "1.1.0",
  "pipeline_version": "0.1.0",
  "document_group_id": "b1f0…",
  "results": [ { "index": 0, "document": {…}, "classification": {…}, "quality": {…}, "fields": {…}, "validation": {…} } ]
}
```

Single-result illustration (full detail):

```json
{
  "schema_version": "1.1.0",
  "pipeline_version": "0.1.0",
  "document_group_id": "b1f0…",
  "processed_at": "2026-11-26T19:20:31+03:30",
  "source": {
    "file_name": "id_front.jpg",
    "file_hash_sha256": "…",
    "bytes": 812345,
    "mime": "image/jpeg",
    "width": 3024,
    "height": 4032
  },
  "status": "ok",
  "document": {
    "type": "national_id",
    "type_fa": "کارت ملی",
    "design": "new",
    "face": "front",
    "vehicle_category": null,
    "vehicle_category_fa": null
  },
  "classification": {
    "confidence": { "type": 0.93, "design": 0.81, "face": 0.95, "vehicle_category": null },
    "method": "hybrid_visual_textual",
    "forced": false,
    "evidence": [
      { "signal": "text.lexicon", "value": "کارت ملی", "vote": "national_id", "weight": 0.45 },
      { "signal": "visual.chip", "value": true, "vote": "national_id:new", "weight": 0.20 },
      { "signal": "visual.aspect", "value": 1.59, "vote": "id_card_form_factor", "weight": 0.15 }
    ]
  },
  "quality": {
    "passed": true,
    "metrics": { "short_side_px": 2260, "blur_var": 412.7, "glare_ratio": 0.004, "exposure_mean_l": 141.2, "coverage": 0.86 },
    "rotation_applied": 0,
    "rectified": true
  },
  "processing": {
    "preprocess": [{ "step": "warp", "params": { "dst_size": [1000, 630] } }],
    "ocr": { "engine": "paddleocr", "model_rec": "fa_PP-OCRv4", "passes": 2, "elapsed_ms": 1840 }
  },
  "fields": {
    "first_name": { "value": "علی", "raw": "علی", "confidence": 0.98, "source": { "bbox": [120, 210, 260, 246] }, "normalized": true, "validation": "pass" },
    "national_code": { "value": "0012345678", "raw": "۰۰۱۲۳۴۵۶۷۸", "confidence": 0.97, "source": { "bbox": [412, 288, 690, 318] }, "normalized": true, "validation": "pass" }
  },
  "output_policy": {"canonical_script": "fa", "digits": "۰۱۲۳۴۵۶۷۸۹",
                    "raw_untouched": true, "value_ascii_companion": true},
  "vehicle_identity": null,
  "validation": {
    "passed": true,
    "checks": [{ "field": "national_code", "rule": "mod11_check_digit", "result": "pass" }],
    "errors": [],
    "warnings": []
  },
  "warnings": [],
  "error": null,
  "timing_ms": { "quality": 120, "classify": 640, "extract": 1180, "total": 1940 }
}
```

*Retake case:* `status: "needs_resubmission"`, `document: null`, `fields: null`, `error: {code, message_fa, message_en, retake_required: true, details:{}}`.

*`vehicle_identity`* is populated only for `vehicle_registration_card` and `vehicle_title_deed` (see §8.4 for its shape), `null` otherwise.

*Design notes:* values are always strings (never coerced numbers) so leading zeros and Persian text survive; `null` for not-found; ISO-8601 for `processed_at`; `file_hash_sha256` so the backend can dedupe and so re-uploads are traceable. **[DECISION]**

---

## 11. Extractor module contract (Part 1 modularity)

### 11.1 Interface (`extractors/base.py`)

```python
class Extractor(ABC):
    document_type: DocumentType
    design: Design
    face: Face
    schema_key: str                 # → schemas/<schema_key>.json

    def probe_labels(self) -> list[str]: ...          # 2-3 discriminating labels (face disambiguation)
    def extract(self, ctx: ExtractionContext) -> ExtractionResult: ...
    def validate(self, fields: dict) -> ValidationReport: ...
```

`ExtractionContext` carries: canonical frame (rgb + bin), OCR text nodes (already computed), config handles, logger, per-type `field_maps` entry, and `vehicle_category`.
`ExtractionResult` carries: `fields`, `warnings`, `debug` (ROI boxes chosen, candidates rejected).

### 11.2 Registry

`registry.py` maps `(type, design, face) → Extractor` instance via decorator; the pipeline only ever touches the registry (open/closed: adding a document type = add package + config entries, no core edits).

### 11.3 One module per (type × design × face)

6 types × 2 designs × 2 faces = **24 extractor modules**, each ≤ ~250 lines, each importing only `base`, `ocr`, `normalize`, `validate` — no cross-imports between document packages. Vehicle category profiles are data (`config/field_maps.yaml`), not separate modules.

### 11.4 Standalone execution

Each module is a valid `python -m` entry point, e.g.:

```
python -m dococr.extractors.national_id.new_front path/to/front.jpg --out out.json --no-quality-gate
```

This satisfies "standalone scripts" literally: no classifier, no registry, only the shared preprocess/OCR helpers.

---

## 12. Interfaces

### 12.1 CLI (v1 mandatory)

```
dococr identify  <img>                    # classification only
dococr extract   <img> [-o out.json] [--pretty] [--force TYPE] [--no-enhance]
                        [--debug-dir DIR] [--vehicle-photo IMG]
dococr batch     <dir> -o <outdir> [--jobs N] [--strict] [--recursive]
dococr validate-config                   # sanity check config YAMLs against schemas
dococr models-info                       # which PaddleOCR models are vendored
```
Exit codes: `0` ok, `2` retake-required, `3` identification failure, `4` internal error, `5` config error.

### 12.2 Library

```python
from dococr import process, identify
result: dict = process(image_bytes_or_path, options=Options())
```

### 12.3 Optional service (FastAPI) — **deferred to v2** (owner decision D3)

Not part of v1. The library entry point in §12.2 is designed so the service can be added later as a thin wrapper without touching the pipeline: stateless `POST /v1/extract` (multipart or base64) → envelope, `POST /v1/identify`, `GET /v1/health`, `GET /v1/schema/{type}`; one worker = one PaddleOCR instance; process-worker concurrency; ~20 s timeout; no image written to disk (temp file deleted in `finally`). Design is recorded here only so v1 does not accidentally preclude it (no global mutable state, no CLI-only assumptions in the core).

### 12.4 Batch/backend integration

`batch` writes `<outdir>/<file_stem>.json` plus `_summary.jsonl` (`file`, `status`, `error.code`, `type`, `confidence`, `elapsed_ms`) — the summary is what a DB loader consumes.

---

## 13. Build order (executes only after the owner's go-ahead)

| Milestone | Content | Exit criterion |
|---|---|---|
| **M0** | Repo scaffold, `config/*.yaml` skeleton, `errors.py`, envelope schema, CLI skeleton, test harness. No CV yet. | `dococr --help` works, envelope schema validates a hand-written fixture. |
| **M1** | Ingest + quality gate + rectify/enhance + debug visualisations. | Fixture set passes/fails the gate as expected with a manual review grid. |
| **M2** | Classifier (visual + textual + fusion) with explainable evidence; `identify` working for all 6 types × 2 designs × 2 faces. | ≥95% correct (type, design, face) on the owner's template set; zero silent misroutes; confusion matrix committed. |
| **M3** | Extractors, **one document type at a time, end-to-end**, in the order templates arrive (proposed: `national_id` → `vehicle_registration_card` → `military_service_card` → `passport` → `vehicle_title_deed` → `birth_certificate`; printed-first, handwritten last). | Per-type: golden-JSON regression green; field-level accuracy report per type. |
| **M3b** | Vehicle identity: catalogue matching + WMI decode (§8.4 tiers 1–2) inside the vehicle extractors; `vehicle_identity` block in the envelope. | Edge-case suite (product codes 131/206/405, Persian digit variants, motorcycle/truck names) ≥95% correct on printed-text cases. |
| **M3c** | **Only if the owner supplies the labelled image set:** visual make/model classifier (§8.4 tier 3), ONNX, disabled-by-default. | top-1 ≥ 0.85, top-3 ≥ 0.95 on the owner's test split; otherwise stays disabled. |
| **M4** | Batch mode, summary output, CLI polish, standalone `python -m` extractor entry points, README with field dictionaries. | Batch over 50 mixed images, deterministic ordering, no crash. |
| **M5** (v2) | FastAPI service (§12.3), Dockerfile, transliteration, multi-page booklets, handwritten model, tamper heuristics. | — |

**Working agreement (confirmed, D1):** the owner supplies template images **per document type** (both designs, both faces) as we reach that type. Each extractor's field list and ROIs are finalised against those templates *before* M3 work on that type starts, and §7 of this file is updated as each type is confirmed. Until a type's templates exist, its §7 field list is the [TBD] proposal and its extractor is **not** written.

---

## 14. Status of questions

### 14.1 Answered (folded into this spec)

| # | Question | Answer | Effect on spec |
|---|---|---|---|
| D1 | How/when are templates supplied? | **Per document type**, as we build | §13 working agreement; per-type M3 slices; §7 lists stay `[TBD]` until each type's templates land |
| D3 | Delivery form for v1 | **CLI / batch only** | §12.1/12.4 are v1; §12.3 FastAPI → v2 (M5); core kept service-ready anyway |
| D4 | Vehicle "types and models" | **Actual make/model recognition required** | New §8.4 (3 tiers), `vehicle_identity` envelope block, `config/vehicle_catalogue.yaml`, `vin_wmi.yaml`, M3b/M3c milestones |

### 14.1a Findings from the first template (id old) — measured, 2026-11-26

| # | Finding | Consequence |
|---|---|---|
| F1 | The photo contains **both sides of one card** (1080×762 portrait, two laminated cards on white paper) | §4.1 multi-side detection; envelope `results[]` |
| F2 | Card occupies **604×419 px ≈ 180 DPI**; ID-1 is 85.6 mm wide. Text height of small labels ≈ 10–12 px | Below the §6.3 resolution threshold → this template passes classification but individual small fields (red serial) are at the OCR limit. **For field-level acceptance tests a ≥300 DPI capture (card short side ≥ 1000 px) is requested** |
| F3 | All digit values are **blacked out** in the supplied template (national code, birth date, شناسنامه no., postal code, valid-until, long number) | Alphabetic fields (نام/نام خانوادگی/نام پدر) are validated end-to-end; **numeric fields validated against synthetic OCR-node fixtures + unit tests**, and will be re-validated when an unredacted sample arrives. This is a test-data limitation, not a code path gap |
| F4 | `arabic_PP-OCRv5_mobile_rec` returns Arabic codepoints (`ك`,`ي`,`ى`,`ة`) for Persian text | §7.7 rule 2 is mandatory; measured that labels match only after normalisation |
| F5 | The back's `کد پستی` label is **not detected at all** by OCR, and the barcode is not decoded | ROI + pattern fallback is required for `postal_code` and the long number (§7.1.2) |
| F6 | The red serial is partially read (`٤٨٥٣` of ~9 digits) even at 6× upscale | Design-specific red-mask pipeline + digit-count check + low-confidence flag; never padded |
| F7 | `PP-OCRv5_server_det` OOM-kills a 2 GB container; `enable_mkldnn=True` crashes on this CPU | §9.1 pins mobile det + `enable_mkldnn=False` |

### 14.2 Open — currently blocking

**Q-A — Handwriting scope (D2, owner said "I'll give you the information").** Pending owner input: does old handwritten `شناسنامه`/old designs need **full** handwritten extraction (⇒ dedicated handwriting model, v2-scale) or is the **restricted high-value subset** of §7.6 acceptable for v1? Interim position used in this spec: restricted subset + `W_HANDWRITING`.

**Q-B — Vehicle image dataset for §8.4 tier 3 (blocking M3c only).** Labelled make/model photos (≥50–100 per class, with a test split) — needed only if the visual tier is wanted. Tier 1+2 (text + VIN) proceed without it. Also: whose catalogue is authoritative — the printed strings on the documents, or an external Iranian vehicle list the owner provides?

**Q-C — Old/new definition per type.** Exact visual identification of "old design" vs "new design" for each of the 6 types, to be confirmed from each type's templates as they arrive (e.g. national ID: paper-vs-smart-card; passport: which two generations; birth certificate: handwritten booklet vs computerised).

### 14.3 Defaults accepted unless vetoed (low-risk, proposed)

| # | Item | Default |
|---|---|---|
| D5 | Field **keys** language | English keys (`national_code`), Persian label preserved in `source.ocr_text` and `type_fa` |
| D6 | Output destination | Files / JSON string only; DB loading is a separate adapter written once the DB is named |
| D7 | PaddleOCR packaging | CPU-only, models vendored in `models/`, no runtime downloads |
| D8 | Numeric representation | All values stored as strings (never coerced), `null` = not found |

---

## 15. Acceptance criteria (v1, whole system)

1. For a mixed folder of the owner's fixture images, `batch` produces one valid envelope JSON per image and a summary; ≥95% of images get the correct `(type, design, face)`; zero images are silently routed to the wrong extractor.
2. Every unusable image terminates with a `retake` error containing a Persian user message — never a silent partial success and never a stack trace in the output.
3. Every extractor module runs standalone via `python -m` on a raw image.
4. All field values are digit-normalised ASCII where numeric-by-nature, dates present in both Jalali and ISO forms, checksums evaluated and reported, plate/VIN/MRZ canonicalised.
5. Envelope validates against `schemas/envelope.schema.json`; per-type field presence matches §7 (with `[TBD]` items resolved).
6. Golden tests: for each fixture, a committed expected JSON; deviation is a test failure (with a documented `--update-golden` path).
7. Reproducibility: same image + same config ⇒ byte-identical JSON except `processed_at` / timing fields.
8. No network access at inference; models load from `models/` only.
9. Documented field dictionaries (README) for all 6 types × 2 faces.
10. Per-type accuracy report committed in `tests/reports/`.
11. Vehicle documents emit a valid `vehicle_identity` block (§8.4): `make`, `model`, `category`, `method`, `confidence`, `evidence[]`; when the model is not resolvable the block is `null` with `W_MODEL_UNRESOLVED`, never a fabricated guess.
12. Runs as `dococr extract|identify|batch` on a machine with no GPU and no internet; v1 ships no HTTP server.

---

## 16. Implementation log — national_id / old (v0.4, 2026-11-26)

### 16.1 Built and verified

| Area | State |
|---|---|
| M0 scaffold | ✅ `src/dococr` (26 modules), `config/*.yaml` (all thresholds externalised), `pyproject.toml`, 19 unit tests |
| M1 quality + rectify | ✅ N-card detection (§4.1), minAreaRect+perspective warp, Hough deskew, quality gate with native-resolution measurement |
| M2 classifier | ✅ hybrid visual+textual, explainable `evidence[]`; correctly returns `national_id / old / front` and `national_id / old / back` for the two sides of the reference template |
| M3 extractors | ✅ `national_id/old_front.py`, `national_id/old_back.py` — all owner-specified fields; other 22 modules not written (templates pending, per the working agreement) |
| Envelope | ✅ v1.1.0 with `results[]`, side pairing (`pair_id`, `complete`), `W_SIDE_MISSING` |
| CLI | ✅ `extract` / `identify` / `batch` / `extractors`, `--force`, `--no-quality-gate`, `--debug-dir` |

Reference run on `uploads/IMG_7274.jpeg` (status `ok`, 2 sides, ~7 s cold / ~2.5 s warm for the pair):

```
side 0: national_id / old / front   first_name=کامبیز(0.99) last_name=هجیر(0.99) father_name=پرویز(0.77)
                                    portrait{present:true} ; all digit fields null (redacted in template)
side 1: national_id / old / back    barcode{present:true,text:null} ; digit fields null (redacted)
```

### 16.2 Bugs found and fixed during implementation (all covered by tests)

1. **Regex fallbacks never matched Persian digits** — `find_by_regex` compared ASCII patterns against `۰-۹`/`٠-٩` text. Every numeric ROI fallback (`postal_code`, long number, dates) was silently dead. Fixed by ASCII-normalising before matching (§7.7 rule 1 enforcement). *This is the most consequential bug found; it would have produced silent nulls on every real document.*
2. **Coverage gate was per-card** — with two sides in one photo each covers ~31% of the frame, so both were rejected. Coverage is now gated only when a single document is present.
3. **Native vs canonical resolution** — the gate was measuring the *upscaled* canonical frame (always ≥480 px). It now measures the original quad's short side.
4. **`birth_date` key collision** — the extractor passed the wrong output key and emitted `birth_date` instead of `birth_date_jalali`/`_iso`.
5. **Esfand leap-year handling** — Esfand was capped at 29 days, rejecting valid dates in leap years (1395, 1399, 1403…). Now uses the 33-year leap cycle.
6. **Label-node geometry** — ROI filtering depended on callers remembering to set relative boxes; `ExtractionContext` now normalises all node geometry on construction.
7. **Classifier score >1** — design scores reached 1.55; all dimension scores are clamped to [0,1] before the margin test.
8. **Lexicon collisions** — «شماره شناسنامه» on the ID front was voting `birth_certificate`; «جمهوری اسلامی ایران» was voting `passport`. Both corrected (see comments in `config/lexicon_fa.yaml`).

### 16.3 Honest-failure contract (the red serial)

Measured on the reference template: masked colour isolation recovers **3–4 of the expected 8–10 digits**
("8535" @0.80, "4853" @0.61, "852" @0.83); whole-frame OCR sees 7 ("٥٤٤٨٥٣٢"). None reaches the
expected length, so the field is emitted as `value: null` with `validation: "not_found"` **and every
attempt preserved in `source.attempts` / `source.rejected_frame_reads`**. A partial number is never
written as a value, because a silently wrong serial number in a database is worse than a null.

### 16.4 Blockers for continuing this document type

1. **Unredacted, higher-resolution sample** of both sides — the supplied template blacks out every digit and is ~180 DPI, so the numeric fields cannot be validated end-to-end (alphabetic fields and all patterns are validated via fixtures + unit tests instead).
2. **New-design (کارت هوشمند ملی) templates**, both faces — blocks `national_id/new_front.py` and `new_back.py`.
3. **Confirm the expected digit count of «شماره قرمز»** (currently 8–10, inferred) and whether the long number on the back is always 9-2-3-5.

### 16.5 Canonical output form (v0.5)

Owner requirement: mixed-language captures must not produce a mixed-script database. Implemented as
§7.8 — one choke point at the JSON boundary, `config/output.yaml` policy file, `value_ascii`
companion, ASCII-preserved technical keys, and an `output_policy` block in the envelope.
Nine tests in `tests/test_output_policy.py` pin the behaviour (English digits, Arabic-Indic digits,
Arabic letter codepoints, nested dicts, `raw` immutability, ISO/MRZ preservation, and validation
still passing on Persian values). Note the bug this surfaced: **Arabic-Indic digits (`٠-٩`) were
passing through unchanged** — only ASCII→Persian was mapped at first.
