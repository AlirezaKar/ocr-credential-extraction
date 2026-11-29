# Authoring a template

A template represents **one owner-selected document design, version, and side**. The bundled `synthetic_card_front` is fictional and is provided only as a complete configuration example. Obtain permission to use representative samples, store them privately, and do not put personal values or photographs in reference assets. Avoid claiming production support until the owner selects a layout and its evaluation is complete.

Put one JSON file per layout in a directory and run `document-ocr list-templates --templates /path/to/templates` to validate the registry. The directory replaces (does not extend) the bundled registry. IDs and field names must be unique lowercase ASCII identifiers (`a-z`, `0-9`, `_`, starting with a letter). All unknown keys, invalid rectangles, missing assets and duplicate template IDs are rejected before processing.

## Coordinates and metadata

- `reference_width`, `reference_height`: dimensions in pixels of an upright, aligned reference document. Their product is limited to 40 million pixels.
- `roi`: `[x1, y1, x2, y2]` in reference pixels, with origin at the upper left. `x1`/`y1` are inclusive; `x2`/`y2` are exclusive. Rectangles must be nonempty and entirely inside the reference. `margin` adds pixels around the ROI and is clipped to the document boundary.
- `template_id`, `document_type`, `version`, `side` and `allowed_inputs` record the actual design and compatibility. `ocr_language` is currently `fa`.
- `production_ready` defaults to `false`. When false, output always carries `non_production_template` and requires review. Setting it to true is an owner decision, **not** certification; only do so after representative evaluation and privacy review.

See `src/document_ocr/templates/configs/synthetic_card.json` for a fictional example. Every ROI must tightly surround **one upright line of text**, excluding labels, borders, and other lines: Hezar CRNN v2 is a recognizer, not a detector. Mark verified single-line fields with `"text_layout": "single_line"`. The default `"unknown"` always requires review with Hezar, even when the score is high. `"multiline"` is rejected with `ocr_failure`: first segment such a field into separate single-line ROIs outside this pipeline, or use a suitable detector/recognizer. A template declaration is an owner assertion, not automatic line detection.

For each field, supply its ROI, `profile` (`persian_text`, `numeric`, `alphanumeric`, `date`), and appropriate `validation`. Profiles are hints and do not restrict Hezar's alphabet: only rules configured under `validation` are checked. The model vocabulary contains no Latin letters, so `alphanumeric` fields always need review and VIN/other Latin text cannot be reliably extracted. Set normalization with `persian_characters`, `digits` (`ascii`, `persian`, or `preserve`), and `whitespace`; transformations and original OCR text are retained. Scores are uncalibrated timestep averages, not probabilities that the field is correct; all nonempty Hezar fields require review by default.

Validation supports `required`, `length`, `min_length`, `max_length`, a full-match `allowed_pattern` (the `regex` syntax, with a timeout), `numeric_only`, `national_id_checksum`, and a `date` rule with `format` (`YYYY/MM/DD`, `YYYY-MM-DD`, `YYYYMMDD`) and `calendar` (`jalali` or `gregorian`). The checksum detects certain transcription mistakes; it does not establish that a number belongs to anyone. Optional empty fields with configured rules are `not_applicable`; absent rules are `not_configured` and a nonempty value requires review.

## Preprocessing and fallback

Nothing destructive is applied unless configured. `preprocessing.operations` can contain distinct operations from `grayscale`, `contrast` (CLAHE), `denoise` (mild blur), `adaptive_threshold`, and `upscale`. `upscale` only runs below `upscale_below_height` and is capped by `upscale_factor` (at most 4). `quality_overrides` can add operations for `low_resolution`, `low_effective_resolution`, `blurry`, `dark`, `bright`, `low_contrast`, `white_clipping_or_glare`, or `black_clipping_or_shadow`.

Define `retry_preprocessing` as a list of up to two alternative preprocessing configurations. A retry is triggered by an OCR/preprocessing error, failed validation, or low/missing confidence; the global retry limit can reduce or disable it. Both the original and retry raw text are returned, with the selected attempt identified. The best validated candidate is preferred; no automatic character substitutions or undocumented corrections are made.

## Automatic matching

`matching.reference_image` is a relative PNG/JPEG path contained under the template directory; it must exactly match the reference dimensions. It should contain only non-personal, stable visual features. `matching.anchors` can specify nonuniform, stable reference ROIs with `min_correlation`. Matching combines aspect/geometry and ORB feature homography; configured anchors are checked with local normalized correlation. At least two strong anchors are required if ORB provides no evidence. Geometry alone is never enough. Tune `min_score`, `min_visual_score`, `ambiguity_margin`, `min_feature_matches`, and `min_inliers` against a representative set; similar candidates are rejected rather than forced. An explicit template does not require a reference image.

Automatic matching is not document authenticity verification. Layouts with similar printed features may still be confused, and hostile or unusual inputs can defeat these heuristics. A failed alignment, unknown layout, or ambiguity must be handled rather than retried indefinitely or accepted.
