# Evaluation and release status

## Status and missing evidence

**Neither release is accepted yet.** No owner-selected real Iranian ID/vehicle layout, reference asset or representative private evaluation set was supplied. The bundled fictional card exercises the machinery; it is not a real document. Real-world Persian recognition accuracy, automatic template accuracy, alignment success, review/failure rates and latency distributions remain unmeasured. Default thresholds and the Hezar score are uncalibrated. Validation and quality checks can produce false positives or negatives, and no OCR output verifies identity or authenticity.

To make a release decision, select each exact design/version/side and build a securely stored evaluation set with ground-truth normalized field values. Include clean scans, scanned and multi-page PDFs, straight and perspective photographs, low light, blur, different resolutions, glare/shadow and minor occlusion. Include unknown designs and similar layouts. Record device, resolution, model versions, thresholds, cold/warm conditions and sample counts. Compare exact field match, character error rate (CER), automatic template accuracy, human-assessed alignment success, review/failure rates, and median/p95 latency separately for each template and condition. Review failures and privacy practices before enabling a real template.

## Fictional Hezar-format smoke test (not a benchmark)

Recorded 2026-11-29 on Linux x86-64, 2 virtual CPUs (Intel Xeon 2.60 GHz), Python 3.11, Hezar 0.44.0, PyTorch 2.6.0 CPU inference, OpenCV 4.10.0, NumPy 2.3.5 and PyMuPDF 1.28.2. In this environment the installed PyTorch wheel included CUDA libraries but inference was explicitly on CPU. The smoke test used the `model.pt` in the public [`AliNajafpour/tablokhan-ocr` repository](https://github.com/AliNajafpour/tablokhan-ocr/blob/6455941e25212308b5973e70596358fd8bd0f96b/scripts/download_models.py) at commit `6455941e25212308b5973e70596358fd8bd0f96b` (SHA-256 `86d1ba4e521a49080fc4bc2bde2dfabfe063d7ac60e26b0298e12bee0665ce6d`). Its download script says it loads `hezarai/crnn-base-fa-v2` and re-saves it, but **the weights differ byte-for-byte from the official file and their identity was not independently verified**. The two configuration files used in the test match the official Git blob IDs for revision `543881fc1d4eb8e409f7351466eecb0370af3fd0`. No weights are committed. Obtain and verify the official files as described in the [README](../README.md); the official weight file itself could not be downloaded in this restricted test environment and has not been separately smoke-tested here.

Dataset: **one** procedurally generated 1000 × 630 PNG with three fictional Persian/numeric single-line values, explicit fictional template and `--alignment skip`; truth is in `examples/synthetic_truth.json`. There are no genuine documents, real personal data, photos, PDFs or adverse conditions in the baseline. First-page latency includes cold model initialization.

| Metric | Observed synthetic result | Interpretation |
|---|---:|---|
| Exact field match | 3/3 | One artificial image only |
| CER | 0 edits / 31 reference characters | Not a real-world accuracy estimate |
| Template accuracy | 1/1 | Explicit template; not an auto-identification test |
| Alignment success | Not measured | Alignment was skipped, no human assessment |
| Needs review / failed | 1/1 / 0/1 | Fictional template, skipped alignment and uncalibrated score force review |
| Page latency, median / p95 | 3927.771 ms / 3927.771 ms | One cold sample, not a meaningful distribution |
| OCR stage latency | 3901.916 ms | Includes model initialization; timings overlap |

A separate generated 800 × 130 Persian text crop was recognized as `متن آزمایشی`; the fictional digits `۰۰۸۴۵۷۵۹۴۸` were returned as `۰۰۸۴۵۷۹۴۸`, missing a digit despite a high score. This demonstrates why an apparently high score is not sufficient: configured length/checksum rules can catch some errors, but cannot catch all of them. Neither observation is an accuracy estimate. The optional CPU smoke tests block socket connections and use fictional fixtures; set `DOC_OCR_HEZAR_MODEL_DIR` to a trusted local model directory and run `pytest -q`. Results and timing will vary with hardware, weights and fonts.

Reproduce the card exercise with the **official** local files after setup (the result may differ from the recorded third-party checkpoint above):

```bash
python examples/generate_synthetic.py /tmp/synthetic.png
document-ocr extract /tmp/synthetic.png --template synthetic_card_front --alignment skip \
  --output /tmp/synthetic-results.json  # exit 2 means needs review
document-ocr evaluate --truth examples/synthetic_truth.json \
  --results /tmp/synthetic-results.json --output /tmp/synthetic-metrics.json
```

Use new output paths each time; result files can contain personal data for real inputs.

## Stage diagnostics

`document-ocr test preprocess` runs loading, quality, alignment, ROI cropping and primary preprocessing without a model or truth data. `document-ocr test process` exercises one pre-cropped line with the model independently of templates (or optionally with one template field's rules). `document-ocr test evaluate` runs a built-in, deterministic match/mismatch evaluator check with no inputs, or evaluates supplied `--truth` and `--results` files. `passed` means the stage ran, not that OCR is accurate; inspect validation, warnings and review flags. See the [README](../README.md#test-one-stage-at-a-time) for commands and privacy details. The separate crop-test JSON is not an extraction batch and cannot itself be fed into the evaluator.

## Evaluating a private set

Create a manifest like `examples/synthetic_truth.json`. Each sample has a **unique sanitized basename and 1-based page number**, true `template_id`, a `condition` label, and normalized expected `fields`. Filenames/page pairs must be unique; use distinct basenames for files from different directories. Optionally add `alignment_correct: true` or `false` **only after a human has inspected that particular aligned output**. Leave it unset when alignment has not been checked; the metric then reports no human-reviewed denominator, not a claimed success. Do not place names, IDs, or other sensitive values in dataset/condition descriptions.

Run extraction over the exact manifest set, then evaluate:

```bash
document-ocr extract data/eval --templates data/templates --auto --format jsonl --output outputs/results.jsonl
document-ocr evaluate --truth data/truth.json --results outputs/results.jsonl --results-format jsonl \
  --output outputs/metrics.json
```

Extraction output contains OCR text, and truth contains personal data; protect and delete both according to your policy. The metric report contains aggregate values and owner-supplied dataset/condition labels, not ground-truth field values. Missing, unmatched, or duplicate filename/page pairs are errors rather than silently excluded. `exact_field_match` uses normalized output exactly as returned; CER is total Levenshtein edits divided by total reference characters. An explicit template contributes to template accuracy but does **not** test automatic identification. Alignment success is calculated only over manually annotated samples. Review rate is the fraction with status `needs_review`; failure rate is the fraction with status `failed`. p95 uses the nearest-rank method.

`processing.timings_ms` includes input, quality, alignment or combined automatic matching/alignment, ROI, preprocessing, OCR, validation, fallback and extraction where applicable. Extraction contains OCR and validation, and fallback overlaps its component stages; do not sum these timings. Per-stage summaries cover only pages where that stage ran. JSONL avoids loading all results at once; evaluating a manifest keeps the manifest and latency observations in memory and is intended for a manageable evaluation set, not an unbounded stream.
