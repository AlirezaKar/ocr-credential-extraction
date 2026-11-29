# Iranian Document OCR --- Specifications

**Document:** `specs.md`\
**Project:** Local-first Iranian ID card and vehicle-document
information extraction\
**Status:** Development specification\
**Target releases:** v0.1 and v0.2

------------------------------------------------------------------------

## 1. Project overview

Build a Python application that accepts scanned documents and mobile
photographs of a limited, known set of Iranian identity and vehicle
documents, extracts selected fields, validates the results, and returns
structured JSON.

The initial system uses:

-   OpenCV for image processing, geometric correction, and
    template-based region extraction.
-   PyMuPDF for PDF page rendering.
-   PaddleOCR with a Persian-capable pretrained recognition model for
    OCR.
-   Python rules and Pydantic for normalization, validation, and output
    schemas.

The system must not require custom model training in v0.1 or v0.2.

### Core design principles

1.  Prefer deterministic template-based extraction when document layouts
    are known.
2.  Keep OCR, image processing, template configuration, and validation
    separate.
3.  Preserve source images and intermediate results when debug mode is
    enabled.
4.  Never silently treat invalid or uncertain OCR as verified
    information.
5.  Process documents locally by default; do not upload document images
    to external services.
6.  Add machine learning only when evaluation demonstrates a specific
    need.

## 2. Supported input and scope

### Supported inputs

-   JPEG and PNG images.
-   PDF files, including scanned PDFs.
-   Multi-page PDFs, processed page by page.
-   Scanned pages and photographs of physical documents.

### Initial document scope

The first templates should be explicitly selected and documented by the
project owner. Examples may include:

-   Iranian national identity card, supported version and side.
-   Iranian vehicle documents, supported version and side.
-   Other Iranian credentials added as separate templates.

Each supported document design must have its own template configuration
and representative test samples.

### Out of scope for v0.1 and v0.2

-   Arbitrary worldwide document understanding.
-   Guaranteed extraction from every document design.
-   Custom YOLO or OCR model training.
-   Cloud OCR or remote image processing.
-   Automatic acceptance of all extracted values without validation.
-   Handwriting recognition as a guaranteed capability.
-   Tampering, authenticity, or identity verification.
-   Database, user-account, or web-interface requirements unless added
    separately.

------------------------------------------------------------------------

# Release v0.1 --- Basic template-based extraction

## 3. Goal

Deliver a minimal end-to-end pipeline that can process a known document
template, align it, crop configured fields, run pretrained OCR, and
produce structured JSON.

The release should prove that fixed-region extraction is viable before
adding complex detection or fallback logic.

## 4. Functional requirements

### FR-0.1-01 --- Input loading

The application must:

-   Accept a path to a JPG, PNG, or PDF.
-   Validate that the file exists and can be decoded.
-   Render PDF pages individually using PyMuPDF.
-   Return a clear error for unsupported, corrupt, or empty input.
-   Process each page independently.

### FR-0.1-02 --- Image normalization

The application must:

-   Convert input to a supported OpenCV image representation.
-   Correct EXIF orientation where applicable.
-   Preserve the original image for diagnostics.
-   Avoid destructive preprocessing unless configured.

### FR-0.1-03 --- Document alignment

For photograph inputs, implement an initial OpenCV-based document
alignment routine:

1.  Convert to grayscale.
2.  Apply modest blur or noise reduction if needed.
3.  Detect edges and candidate contours.
4.  Identify a plausible four-corner document boundary.
5.  Order the corners consistently.
6.  Apply perspective transformation with `getPerspectiveTransform` and
    `warpPerspective`.
7.  Normalize the result to the template's reference dimensions.

For scans or images already aligned to the page, allow alignment to be
skipped or use a simpler resize/crop path.

If reliable corners cannot be found, return an alignment failure rather
than silently using incorrect coordinates.

### FR-0.1-04 --- Template configuration

Each template must be defined outside application logic in a JSON
configuration file.

A template configuration must contain:

-   Unique template ID.
-   Document type.
-   Version.
-   Side (front/back, when applicable).
-   Reference width and height.
-   Field definitions.
-   ROI coordinates for each field.
-   OCR language or recognition profile.
-   Expected format or length, when applicable.

Coordinates must use a documented convention: `[x1, y1, x2, y2]` in
reference-image pixels.

### FR-0.1-05 --- Template selection

In v0.1, template selection may be explicit through a command-line
argument or configuration setting.

Automatic identification of arbitrary document versions is not required.

If a requested template is incompatible with the input or missing,
return a clear error.

### FR-0.1-06 --- ROI extraction

For each configured field:

-   Map its ROI to the normalized document.
-   Crop the field.
-   Preserve a small configurable margin where appropriate.
-   Reject invalid or out-of-bounds ROI definitions.
-   Support optional field-specific preprocessing.

### FR-0.1-07 --- OCR

Integrate PaddleOCR using a pretrained model that supports Persian
(`fa`), such as the appropriate PP-OCRv5 Arabic-script recognition
model.

Requirements:

-   Load OCR models once per process, not once per field.
-   Provide a field-level OCR interface.
-   Support Persian text and numeric fields.
-   Return recognized text and available confidence information.
-   Keep OCR engine details behind an interface so another engine can be
    substituted later.

The initial implementation may use PaddleOCR's standard
detection-and-recognition pipeline. Recognition-only inference on
predefined crops is an optimization, not a v0.1 requirement.

### FR-0.1-08 --- Text normalization

Implement configurable normalization that can:

-   Normalize Arabic and Persian forms of `ي/ی` and `ك/ک`.
-   Convert Persian and Arabic digits to a consistent digit
    representation.
-   Normalize whitespace.
-   Preserve the raw OCR result alongside normalized output.

Do not discard the raw OCR text.

### FR-0.1-09 --- JSON output

Return a JSON object containing:

-   Input file identifier or safe filename.
-   Page number, when applicable.
-   Selected template ID.
-   Extracted fields.
-   Raw OCR text for each field.
-   Normalized value.
-   OCR confidence, when provided.
-   Validation status.
-   Overall processing status.

A field result should follow a structure similar to:

``` json
{
  "name": {
    "raw_text": "نمونه نام",
    "value": "نمونه نام",
    "ocr_confidence": 0.93,
    "validation": "not_configured"
  }
}
```

The example values are illustrative only.

### FR-0.1-10 --- Error handling

The application must distinguish at least:

-   Input read failure.
-   Unsupported file type.
-   PDF rendering failure.
-   Document alignment failure.
-   Template not found.
-   Invalid template configuration.
-   ROI extraction failure.
-   OCR failure.
-   Output serialization failure.

A failure in one field should not necessarily prevent other fields from
being processed. The document result must indicate partial failure.

## 5. v0.1 non-functional requirements

-   Run locally on a standard development computer.
-   Support CPU inference.
-   Avoid unnecessary OCR of the full document.
-   Keep model initialization outside the per-document processing loop.
-   Use deterministic configuration and versioned templates.
-   Provide a debug mode that saves aligned images and ROI crops.
-   Do not log extracted personal information by default.

## 6. Suggested v0.1 project structure

``` text
document_ocr/
├── pyproject.toml
├── README.md
├── specs.md
├── src/
│   └── document_ocr/
│       ├── __init__.py
│       ├── cli.py
│       ├── pipeline.py
│       ├── input/
│       │   ├── loader.py
│       │   └── pdf.py
│       ├── imaging/
│       │   ├── normalize.py
│       │   ├── alignment.py
│       │   └── roi.py
│       ├── templates/
│       │   ├── registry.py
│       │   └── configs/
│       ├── ocr/
│       │   ├── base.py
│       │   └── paddle.py
│       ├── extraction/
│       │   ├── normalize_text.py
│       │   └── result.py
│       └── schemas/
│           └── output.py
├── tests/
│   ├── unit/
│   ├── integration/
│   └── fixtures/
└── data/
    ├── templates/
    ├── samples/
    └── outputs/
```

Sensitive sample documents must not be committed to source control.

## 7. v0.1 acceptance criteria

The release is accepted when:

1.  A supported image and PDF can be loaded and processed.
2.  At least one real document template is configured.
3.  A correctly aligned sample produces the expected ROI crops.
4.  OCR results are returned in the defined JSON structure.
5.  Persian text and digits are normalized consistently.
6.  Invalid input and failed alignment produce explicit errors.
7.  The OCR model is initialized only once per process.
8.  A repeatable test set and baseline metrics are recorded.
9.  Debug artifacts can be enabled without exposing personal data in
    normal logs.

No universal accuracy percentage is promised before a representative
evaluation set exists. Record exact field-match accuracy and processing
latency for the baseline.

------------------------------------------------------------------------

# Release v0.2 --- Robustness and controlled fallback

## 8. Goal

Improve v0.1 so it handles a wider range of capture conditions and known
document variants reliably, while retaining template-based extraction as
the preferred path.

v0.2 should focus on failures observed in v0.1 evaluation rather than
adding unrelated features.

## 9. Functional requirements

### FR-0.2-01 --- Image quality assessment

Before extraction, calculate basic quality indicators, such as:

-   Image dimensions and effective resolution.
-   Blur estimate.
-   Brightness and contrast.
-   Clipping or overexposure indicators.
-   Possible glare or severe shadow indicators, where practical.

Quality checks should produce warnings and routing decisions, not claim
that an image is guaranteed readable.

If quality is below a configured threshold, return a quality warning or
request a better image.

### FR-0.2-02 --- Improved alignment

Improve the v0.1 alignment path with:

-   Multiple candidate contour evaluation.
-   Aspect-ratio checks against known templates.
-   Consistent corner ordering.
-   Border and background robustness.
-   Optional thresholding strategies.
-   Alignment confidence or quality score.

Do not accept a low-quality perspective transform without checking it.

### FR-0.2-03 --- Automatic template identification

Implement template selection for the configured set of known templates.

The identification process should combine available signals:

1.  Aspect ratio and geometry.
2.  Stable visual feature matching (for example, ORB).
3.  Reference or anchor-region matching.
4.  Optional OCR of distinctive printed labels.
5.  A configurable scoring and acceptance threshold.

The system must be able to return `unknown_template` or
`ambiguous_template`.

It must not force a template selection when the evidence is
insufficient.

### FR-0.2-04 --- Template registry improvements

The registry must support:

-   Listing available templates.
-   Template metadata and version.
-   Template compatibility constraints.
-   Configurable matching thresholds.
-   Field-level extraction settings.
-   Template validation before processing.

Adding a supported document version should primarily require adding a
configuration and reference assets, not modifying the core pipeline.

### FR-0.2-05 --- Conditional preprocessing

Implement configurable preprocessing profiles for ROIs, such as:

-   Grayscale.
-   Contrast normalization.
-   Mild denoising.
-   Adaptive thresholding.
-   Upscaling small text crops.

Do not apply every operation to every field.

Choose a profile based on field type and image-quality assessment.
Preserve the original crop for comparison and debugging.

### FR-0.2-06 --- Field-specific OCR profiles

Support profiles such as:

-   Persian text.
-   Numeric-only fields.
-   Alphanumeric serials.
-   Date fields.

The system may use different OCR settings or postprocessing per profile.

If the OCR engine does not support a true restricted character set,
apply conservative postprocessing and validation rather than assuming
the recognizer is constrained.

### FR-0.2-07 --- Validation rules

Add configurable field validators:

-   Required field.
-   Minimum/maximum length.
-   Allowed character classes.
-   Numeric-only rule.
-   Date format and date validity.
-   Iranian national ID checksum validation, where applicable.
-   Document-specific format rules.

Validation outcomes must distinguish:

-   `passed`
-   `failed`
-   `not_configured`
-   `not_applicable`

Validation must not modify a value silently. If correction or
normalization occurs, retain the raw OCR text and record the
transformation.

### FR-0.2-08 --- Confidence and review routing

Create a review decision based on a combination of:

-   OCR confidence, when available.
-   Field validation.
-   Template identification confidence.
-   Alignment quality.
-   Required-field completeness.

The result should include:

-   `accepted`
-   `needs_review`
-   `failed`

Thresholds must be configurable and evaluated against the test set.

A high OCR confidence alone must never mark a sensitive field as
verified.

### FR-0.2-09 --- Fallback extraction

If template-based extraction fails or required fields are invalid:

1.  Retry with a limited alternative preprocessing profile.
2.  Optionally run full-page OCR to locate text as a fallback.
3.  Attempt to associate detected text with known fields using labels or
    spatial rules.
4.  If still uncertain, return `needs_review`.

Fallback must be bounded. Do not repeatedly run expensive OCR without a
maximum retry count.

### FR-0.2-10 --- Batch processing

Support processing a directory or list of documents.

Requirements:

-   Reuse loaded OCR models.
-   Process pages independently.
-   Return one result per page/document.
-   Continue after a document-level failure.
-   Provide a batch summary with success, review, and failure counts.
-   Avoid unbounded memory use when processing large batches.

## 10. v0.2 non-functional requirements

-   Maintain local-first processing.
-   Avoid logging sensitive extracted values.
-   Provide configurable debug artifact retention.
-   Record processing duration by stage.
-   Keep fallback operations bounded and observable.
-   Preserve backward compatibility with v0.1 output fields where
    possible.
-   Include regression tests for every previously fixed extraction
    issue.

## 11. v0.2 acceptance criteria

The release is accepted when:

1.  The system can identify supported templates automatically on the
    evaluation set.
2.  Unknown and ambiguous templates are rejected safely.
3.  Alignment failures are detected rather than silently accepted.
4.  Quality warnings are produced for unusable images.
5.  Field validation and review routing are operational.
6.  Fallback processing is bounded and produces explicit outcomes.
7.  Batch processing continues after individual failures.
8.  Stage-level latency and field-level accuracy are measured.
9.  Regression tests demonstrate that v0.1 supported cases still work.
10. All acceptance metrics are documented with the dataset composition
    and test conditions.

------------------------------------------------------------------------

# 12. Output schema contract

The exact schema should be implemented with Pydantic and versioned.

A suggested top-level structure:

``` json
{
  "schema_version": "0.2",
  "document_id": "generated-safe-id",
  "source": {
    "filename": "input.jpg",
    "page_number": 1
  },
  "document": {
    "type": "national_id",
    "version": "new",
    "side": "front",
    "template_id": "national_id_new_front"
  },
  "status": "needs_review",
  "warnings": [],
  "fields": {
    "national_id": {
      "raw_text": "۰۱۲۳۴۵۶۷۸۹",
      "value": "0123456789",
      "ocr_confidence": 0.95,
      "validation": "passed",
      "review_required": false
    }
  },
  "processing": {
    "alignment": "passed",
    "template_match_score": 0.91,
    "duration_ms": 420
  }
}
```

These values are illustrative, not measured.

The output must not contain unnecessary document images or personal
information beyond the requested fields.

------------------------------------------------------------------------

# 13. Evaluation plan

Create a small, representative evaluation set for each template.

Include:

-   Clean scans.
-   Scanned PDFs.
-   Straight-on photographs.
-   Perspective-distorted photographs.
-   Low-light images.
-   Blurry images.
-   Different resolutions.
-   Minor occlusions and shadows.

For each sample, store ground-truth field values securely.

Measure:

  Metric                 Definition
  ---------------------- --------------------------------------------
  Exact field match      Entire extracted field equals ground truth
  Character error rate   Character-level OCR error
  Template accuracy      Correct template selected
  Alignment success      Document correctly normalized
  Review rate            Share routed to manual review
  Failure rate           Share unable to produce a result
  Latency                Median and p95 time per page

Report results separately by template and input condition. An aggregate
score can hide failures on a particular document version.

## 14. Security and privacy

-   Process images locally by default.
-   Do not send images or OCR text to third-party services.
-   Do not log national IDs, names, or other extracted personal
    information.
-   Keep test documents out of public repositories.
-   Make debug image saving opt-in.
-   Define retention and deletion behavior for temporary images and
    outputs.
-   Restrict access to output directories.
-   Treat extracted text as untrusted input.

## 15. Development order

### v0.1 implementation order

1.  Define one document template and its fields.
2.  Implement image/PDF loading.
3.  Implement perspective correction.
4.  Implement template configuration and ROI cropping.
5.  Integrate PaddleOCR.
6.  Implement text normalization.
7.  Implement JSON output.
8.  Build unit and end-to-end tests.
9.  Measure baseline accuracy and latency.

### v0.2 implementation order

1.  Analyze v0.1 failure cases.
2.  Add image-quality assessment.
3.  Improve alignment and failure detection.
4.  Add automatic template identification.
5.  Add field validators.
6.  Add review routing.
7.  Add bounded fallback extraction.
8.  Add batch processing and stage-level metrics.
9.  Run regression and accuracy evaluation.

## 16. Definition of done

A release is complete only when:

-   Requirements for that release are implemented.
-   Automated tests pass.
-   A representative evaluation set has been processed.
-   Accuracy and latency results are documented.
-   Known limitations are recorded.
-   Sensitive data handling has been reviewed.
-   The system fails explicitly when it cannot produce a trustworthy
    result.

The objective is not to maximize the number of documents processed
automatically. The objective is to extract the supported fields
accurately, quickly, and transparently, while identifying cases that
require human verification.
