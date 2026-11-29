import os

import cv2
import numpy as np
import pymupdf
import pytest

from document_ocr.errors import ErrorCode
from document_ocr.ocr.base import OCRResult
from document_ocr.pipeline import DocumentPipeline
from document_ocr.templates.registry import RegisteredTemplate, TemplateRegistry


def write_image(path, image):
    assert cv2.imwrite(str(path), image)
    return path


def test_end_to_end_preserves_raw_and_routes_unverified_sample_to_review(
    tmp_path, sample, engine, registry, clean_settings, capsys
):
    path = write_image(tmp_path / "sample.png", sample)
    pipeline = DocumentPipeline(
        registry,
        engine,
        template_id="synthetic_card_front",
        alignment="skip",
        settings=clean_settings,
    )
    result = next(pipeline.process([path]))
    assert result.schema_version == "0.2"
    assert result.status == "needs_review"
    assert {"alignment_not_verified", "non_production_template"} <= set(result.warnings)
    assert result.document.template_id == "synthetic_card_front"
    assert result.fields["name"].raw_text == "  علي  كاظمي  "
    assert result.fields["name"].value == "علی کاظمی"
    assert "arabic_letters_to_persian" in result.fields["name"].transformations
    assert result.fields["national_id"].value == "0084575948"
    assert result.fields["national_id"].validation == "passed"
    assert result.fields["birth_date"].validation == "passed"
    assert len(engine.calls) == 3
    assert result.processing.outcome == "completed"
    assert result.processing.timings_ms["ocr"] >= 0
    assert "علي" not in capsys.readouterr().err


def test_detected_alignment_can_be_accepted_but_not_verified(
    tmp_path, photo, engine, registry, clean_settings
):
    first = registry.list()[0]
    # A test-only configuration; this does not imply the fictional layout is real.
    test_template = RegisteredTemplate(
        first.config.model_copy(update={"production_ready": True}), first.path, first.reference
    )
    pipeline = DocumentPipeline(
        TemplateRegistry([test_template]),
        engine,
        template_id="synthetic_card_front",
        settings=clean_settings,
    )
    result = next(pipeline.process([write_image(tmp_path / "photo.png", photo)]))
    assert result.status == "accepted"
    assert result.processing.alignment == "passed"
    assert result.processing.alignment_score >= clean_settings.review.min_alignment_score
    assert "verified" not in result.model_dump_json()


def test_bounded_retry_preserves_both_raw_values(tmp_path, sample, registry, clean_settings):
    class RetryEngine:
        def __init__(self):
            self.numeric_calls = 0

        def recognize(self, image, *, language, profile):
            if profile == "numeric":
                self.numeric_calls += 1
                return OCRResult("۰۰۸۴۵۷۵۹۴۰" if self.numeric_calls == 1 else "۰۰۸۴۵۷۵۹۴۸", 0.98)
            return OCRResult("نمونه" if profile == "persian_text" else "۱۴۰۳/۱۲/۳۰", 0.98)

    engine = RetryEngine()
    pipeline = DocumentPipeline(
        registry,
        engine,
        template_id="synthetic_card_front",
        alignment="skip",
        settings=clean_settings,
    )
    result = next(pipeline.process([write_image(tmp_path / "sample.png", sample)]))
    field = result.fields["national_id"]
    assert field.value == "0084575948" and field.validation == "passed"
    assert field.selected_attempt == 1
    assert [attempt.raw_text for attempt in field.attempts] == ["۰۰۸۴۵۷۵۹۴۰", "۰۰۸۴۵۷۵۹۴۸"]
    assert engine.numeric_calls == 2
    assert result.processing.fallback_attempts == 1


def test_field_ocr_failure_is_partial_and_sanitized(tmp_path, sample, registry, clean_settings):
    class BrokenEngine:
        def recognize(self, image, *, language, profile):
            if profile == "persian_text":
                raise RuntimeError("PII should never escape this exception")
            return OCRResult("0084575948" if profile == "numeric" else "1403/12/30", 0.99)

    clean_settings.fallback.max_retries_per_field = 0
    pipeline = DocumentPipeline(
        registry,
        BrokenEngine(),
        template_id="synthetic_card_front",
        alignment="skip",
        settings=clean_settings,
    )
    result = next(pipeline.process([write_image(tmp_path / "sample.png", sample)]))
    assert result.status == "needs_review"
    assert result.processing.outcome == "partial_failure"
    assert result.fields["name"].error.code == ErrorCode.OCR_FAILURE.value
    assert result.fields["national_id"].value == "0084575948"
    assert "PII should never" not in result.model_dump_json()


def test_debug_artifacts_are_opt_in_and_private(tmp_path, sample, engine, registry, clean_settings):
    path = write_image(tmp_path / "sample.png", sample)
    debug_root = tmp_path / "debug"
    result = next(
        DocumentPipeline(
            registry,
            engine,
            template_id="synthetic_card_front",
            alignment="skip",
            settings=clean_settings,
            debug_dir=debug_root,
        ).process([path])
    )
    artifact = debug_root / f"dococr-{result.document_id}"
    assert {"original.png", "aligned.png", "name_original.png", "national_id_attempt0.png"} <= {
        p.name for p in artifact.iterdir()
    }
    if os.name != "nt":
        assert os.stat(debug_root).st_mode & 0o777 == 0o700
        assert os.stat(artifact / "original.png").st_mode & 0o777 == 0o600
    unmarked = debug_root / ("dococr-" + "a" * 32)
    unmarked.mkdir()
    from document_ocr.imaging.debug import prune_debug

    assert prune_debug(debug_root, 0) == 1
    assert unmarked.exists()


def test_batch_continues_across_invalid_document_and_pdf_pages(
    tmp_path, sample, engine, registry, clean_settings
):
    image_path = write_image(tmp_path / "sample.png", sample)
    ok, encoded = cv2.imencode(".png", sample)
    assert ok
    pdf_path = tmp_path / "sample.pdf"
    pdf = pymupdf.open()
    for _ in range(2):
        page = pdf.new_page(width=1000, height=630)
        page.insert_image(page.rect, stream=encoded.tobytes())
    pdf.save(pdf_path)
    pdf.close()
    invalid = tmp_path / "broken.png"
    invalid.write_bytes(b"not an image")
    settings = clean_settings.model_copy(update={"pdf_dpi": 72})
    pipeline = DocumentPipeline(
        registry, engine, template_id="synthetic_card_front", alignment="skip", settings=settings
    )
    results = list(pipeline.process([invalid, image_path, pdf_path]))
    assert len(results) == 4
    assert results[0].processing.errors[0].code == ErrorCode.INPUT_READ_FAILURE.value
    assert [x.source.page_number for x in results[2:]] == [1, 2]
    assert all(x.status == "needs_review" for x in results[1:])
    assert len(engine.calls) == 9


def test_failed_alignment_and_missing_template_are_explicit(
    tmp_path, engine, registry, clean_settings
):
    path = write_image(tmp_path / "blank.png", np.full((630, 1000, 3), 127, np.uint8))
    result = next(
        DocumentPipeline(
            registry, engine, template_id="synthetic_card_front", settings=clean_settings
        ).process([path])
    )
    assert (
        result.status == "failed"
        and result.processing.errors[0].code == "document_alignment_failure"
    )
    assert result.processing.alignment == "failed"
    result = next(
        DocumentPipeline(
            registry, engine, template_id="missing", alignment="skip", settings=clean_settings
        ).process([path])
    )
    assert result.processing.errors[0].code == "template_not_found"


def test_missing_confidence_needs_review(tmp_path, photo, registry, clean_settings):
    class NoConfidence:
        def recognize(self, image, *, language, profile):
            return OCRResult(
                {"persian_text": "نمونه", "numeric": "0084575948", "date": "1403/12/30"}[profile]
            )

    first = registry.list()[0]
    template = RegisteredTemplate(
        first.config.model_copy(update={"production_ready": True}), first.path, first.reference
    )
    result = next(
        DocumentPipeline(
            TemplateRegistry([template]),
            NoConfidence(),
            template_id="synthetic_card_front",
            settings=clean_settings,
        ).process([write_image(tmp_path / "photo.png", photo)])
    )
    assert result.status == "needs_review"
    assert all(field.review_required for field in result.fields.values())


def test_batch_continues_after_unexpected_page_error(
    tmp_path, sample, engine, registry, clean_settings, monkeypatch
):
    from document_ocr import pipeline as module

    real_assess = module.assess_quality
    calls = 0

    def fail_once(image, settings):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("do not leak this")
        return real_assess(image, settings)

    monkeypatch.setattr(module, "assess_quality", fail_once)
    first = write_image(tmp_path / "first.png", sample)
    second = write_image(tmp_path / "second.png", sample)
    results = list(
        DocumentPipeline(
            registry,
            engine,
            template_id="synthetic_card_front",
            alignment="skip",
            settings=clean_settings,
        ).process([first, second])
    )
    assert [r.status for r in results] == ["failed", "needs_review"]
    assert results[0].processing.errors[0].code == "processing_failure"
    assert "do not leak this" not in results[0].model_dump_json()


def test_failed_validation_in_one_field_does_not_stop_other_fields(
    tmp_path, sample, engine, registry, clean_settings, monkeypatch
):
    from document_ocr import pipeline as module

    real_validate = module.validate
    calls = 0

    def fail_once(value, rules):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError(value)
        return real_validate(value, rules)

    monkeypatch.setattr(module, "validate", fail_once)
    clean_settings.fallback.max_retries_per_field = 0
    result = next(
        DocumentPipeline(
            registry,
            engine,
            template_id="synthetic_card_front",
            alignment="skip",
            settings=clean_settings,
        ).process([write_image(tmp_path / "example.png", sample)])
    )
    assert result.processing.outcome == "partial_failure"
    assert result.fields["name"].error.code == "processing_failure"
    assert result.fields["national_id"].validation == "passed"


def test_invalid_retention_never_deletes_artifacts(tmp_path):
    from document_ocr.imaging.debug import DebugWriter, prune_debug

    root = tmp_path / "debug"
    writer = DebugWriter(root, "b" * 32)
    for value in (float("nan"), float("inf"), -1):
        with pytest.raises(ValueError):
            prune_debug(root, value)
    assert writer.directory.exists()


def test_uncalibrated_hezar_scores_require_review_by_default(
    tmp_path, photo, engine, registry, clean_settings
):
    engine.confidence_calibrated = False
    engine.supports_multiline = False
    engine.supports_latin_letters = False
    first = registry.list()[0]
    template = RegisteredTemplate(
        first.config.model_copy(update={"production_ready": True}), first.path, first.reference
    )
    pipeline = DocumentPipeline(
        TemplateRegistry([template]),
        engine,
        template_id="synthetic_card_front",
        settings=clean_settings,
    )
    path = write_image(tmp_path / "photo.png", photo)
    result = next(pipeline.process([path]))
    assert result.status == "needs_review"
    assert "ocr_score_uncalibrated" in result.warnings
    assert all(field.review_required for field in result.fields.values())

    # This explicit owner opt-in is only appropriate after representative calibration.
    clean_settings.review.allow_uncalibrated_ocr = True
    result = next(pipeline.process([path]))
    assert result.status == "accepted"
    assert "ocr_score_uncalibrated" not in result.warnings


def test_hezar_unknown_multiline_and_latin_require_review_or_fail(
    tmp_path, sample, engine, registry, clean_settings
):
    engine.confidence_calibrated = False
    engine.supports_multiline = False
    engine.supports_latin_letters = False
    original_recognize = engine.recognize

    def recognize_with_alphanumeric(image, *, language, profile):
        return original_recognize(
            image, language=language, profile="numeric" if profile == "alphanumeric" else profile
        )

    engine.recognize = recognize_with_alphanumeric
    clean_settings.review.allow_uncalibrated_ocr = True
    first = registry.list()[0]
    fields = dict(first.config.fields)
    fields["name"] = fields["name"].model_copy(update={"text_layout": "unknown"})
    fields["national_id"] = fields["national_id"].model_copy(update={"profile": "alphanumeric"})
    fields["birth_date"] = fields["birth_date"].model_copy(update={"text_layout": "multiline"})
    template = RegisteredTemplate(
        first.config.model_copy(update={"fields": fields}), first.path, first.reference
    )
    result = next(
        DocumentPipeline(
            TemplateRegistry([template]),
            engine,
            template_id="synthetic_card_front",
            alignment="skip",
            settings=clean_settings,
        ).process([write_image(tmp_path / "card.png", sample)])
    )
    assert result.status == "needs_review" and result.processing.outcome == "partial_failure"
    assert "ocr_line_layout_unverified" in result.warnings
    assert "ocr_latin_characters_unsupported" in result.warnings
    assert result.fields["name"].review_required
    assert result.fields["national_id"].review_required
    assert result.fields["birth_date"].error.code == "ocr_failure"
    assert "single-line" in result.fields["birth_date"].error.message
    assert len(engine.calls) == 2  # Multiline was not silently sent to a recognizer.


@pytest.mark.parametrize("function", ["crop_field", "preprocess"])
def test_unexpected_field_preprocessing_errors_are_isolated_and_logged(
    function, tmp_path, sample, engine, registry, clean_settings, monkeypatch, private_test_logs
):
    from document_ocr import pipeline as module

    original = getattr(module, function)
    calls = 0

    def fail_once(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("PERSONAL INPUT MUST NOT BE LOGGED")
        return original(*args, **kwargs)

    monkeypatch.setattr(module, function, fail_once)
    clean_settings.fallback.max_retries_per_field = 0
    result = next(
        DocumentPipeline(
            registry,
            engine,
            template_id="synthetic_card_front",
            alignment="skip",
            settings=clean_settings,
        ).process([write_image(tmp_path / "private-filename.png", sample)])
    )
    assert result.processing.outcome == "partial_failure"
    assert result.fields["name"].error.code == "roi_extraction_failure"
    assert result.fields["national_id"].validation == "passed"
    logs = (private_test_logs / "document-ocr.jsonl").read_text()
    assert '"type":"RuntimeError"' in logs
    assert "PERSONAL INPUT" not in logs and "private-filename.png" not in logs
