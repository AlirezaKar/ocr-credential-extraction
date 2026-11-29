"""Page-at-a-time extraction pipeline; OCR engines can be injected for testing."""

import time
import uuid
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from document_ocr.config import Settings
from document_ocr.errors import DocumentError, ErrorCode
from document_ocr.extraction.normalize_text import normalize_text
from document_ocr.extraction.validation import validate
from document_ocr.imaging.alignment import Alignment, align_detect, align_skip
from document_ocr.imaging.debug import DebugWriter, prune_debug
from document_ocr.imaging.quality import assess_quality
from document_ocr.imaging.roi import crop_field, preprocess
from document_ocr.input.loader import InputPage, iter_pages
from document_ocr.observability import log_event
from document_ocr.ocr.base import OCREngine, OCRResult
from document_ocr.ocr.hezar import MODEL_DIR_ERROR, MODEL_INIT_ERROR
from document_ocr.schemas.output import (
    Attempt,
    DocumentInfo,
    DocumentResult,
    ErrorInfo,
    FieldResult,
    Source,
)
from document_ocr.templates.matching import identify_template
from document_ocr.templates.registry import RegisteredTemplate, TemplateRegistry
from document_ocr.templates.schema import FieldConfig


def _error(exc: DocumentError) -> ErrorInfo:
    return ErrorInfo(code=exc.code.value, message=exc.message)


def _duration(start: float) -> float:
    return (time.perf_counter() - start) * 1000


def _add_timing(timings: dict[str, float], name: str, start: float) -> None:
    timings[name] = round(timings.get(name, 0) + _duration(start), 3)


def _warning(result: DocumentResult, code: str, *, stage: str, field: str | None = None) -> None:
    if code not in result.warnings:
        result.warnings.append(code)
        log_event(
            "page.warning",
            level="WARNING",
            stage=stage,
            document_id=result.document_id,
            field=field,
            warning=code,
        )


def _attempt_rank(attempt: Attempt) -> tuple[int, int, int, float]:
    status_rank = {"passed": 3, "not_applicable": 2, "not_configured": 1, "failed": 0}
    return (
        int(attempt.error is None),
        status_rank[attempt.validation],
        int(bool(attempt.value)),
        attempt.ocr_confidence if attempt.ocr_confidence is not None else -1.0,
    )


@dataclass
class PreparedPage:
    result: DocumentResult
    template: RegisteredTemplate | None = None
    aligned: np.ndarray | None = None
    debug: DebugWriter | None = None


class DocumentPipeline:
    def __init__(
        self,
        registry: TemplateRegistry,
        engine: OCREngine,
        *,
        template_id: str | None = None,
        automatic: bool = False,
        alignment: str = "detect",
        settings: Settings | None = None,
        debug_dir: str | Path | None = None,
        debug_retention_days: float | None = None,
    ):
        if bool(template_id) == automatic:
            raise DocumentError(
                ErrorCode.INVALID_CONFIGURATION,
                "Choose exactly one explicit template or automatic identification.",
            )
        if alignment not in ("detect", "skip"):
            raise DocumentError(
                ErrorCode.INVALID_CONFIGURATION, "Alignment must be detect or skip."
            )
        if debug_retention_days is not None and (debug_dir is None or debug_retention_days < 0):
            raise DocumentError(
                ErrorCode.INVALID_CONFIGURATION,
                "Debug retention requires a debug directory and a nonnegative duration.",
            )
        self.registry = registry
        self.engine = engine
        self.template_id = template_id
        self.automatic = automatic
        self.alignment = alignment
        self.settings = settings or Settings()
        self.debug_dir = Path(debug_dir) if debug_dir is not None else None
        if self.debug_dir is not None and debug_retention_days is not None:
            try:
                prune_debug(self.debug_dir, debug_retention_days)
            except (OSError, ValueError) as exc:
                raise DocumentError(
                    ErrorCode.INVALID_CONFIGURATION, "Debug retention could not be applied safely."
                ) from exc

    def process(self, inputs: Iterable[str | Path]) -> Iterator[DocumentResult]:
        for page in iter_pages(inputs, self.settings):
            yield self.process_page(page)

    def _debug_image(
        self, debug: DebugWriter | None, name: str, image: np.ndarray, result: DocumentResult
    ) -> bool:
        if debug is None:
            return False
        try:
            debug.image(name, image)
            return True
        except (OSError, ValueError, cv2.error) as exc:
            log_event(
                "debug.artifact_failed",
                level="ERROR",
                exception=exc,
                document_id=result.document_id,
                code="debug_artifact_failure",
            )
            if "debug_artifact_failure" not in result.warnings:
                result.warnings.append("debug_artifact_failure")
            return False

    def _choose_template(
        self, page: InputPage, result: DocumentResult
    ) -> tuple[RegisteredTemplate, Alignment]:
        assert page.image is not None
        if self.automatic:
            result.processing.template_selection = "automatic"
            start = time.perf_counter()
            try:
                match = identify_template(
                    page.image, page.kind, self.registry, self.alignment, self.settings.alignment
                )
            finally:
                _add_timing(result.processing.timings_ms, "template_matching_and_alignment", start)
            result.processing.template_match_score = match.score
            return match.template, match.alignment
        result.processing.template_selection = "explicit"
        template = self.registry.get(self.template_id or "")
        config = template.config
        result.document = DocumentInfo(
            type=config.document_type,
            version=config.version,
            side=config.side,
            template_id=config.template_id,
        )
        if page.kind not in config.allowed_inputs:
            raise DocumentError(
                ErrorCode.TEMPLATE_INCOMPATIBLE,
                "The selected template does not support this input type.",
            )
        start = time.perf_counter()
        try:
            aligned = (
                align_detect(
                    page.image,
                    config.reference_width,
                    config.reference_height,
                    self.settings.alignment,
                )
                if self.alignment == "detect"
                else align_skip(
                    page.image,
                    config.reference_width,
                    config.reference_height,
                    self.settings.alignment,
                )
            )
        finally:
            _add_timing(result.processing.timings_ms, "alignment", start)
        return template, aligned

    def prepare_page(self, page: InputPage) -> PreparedPage:
        """Run the shared input, quality, template, and alignment stages without OCR."""
        start = time.perf_counter()
        result = DocumentResult(
            document_id=uuid.uuid4().hex,
            source=Source(filename=page.filename, page_number=page.page_number),
        )
        result.processing.timings_ms["input"] = page.load_ms
        prepared = PreparedPage(result)
        log_event(
            "page.started",
            stage="preprocessing",
            document_id=result.document_id,
            page_number=page.page_number,
        )
        try:
            if page.error is not None:
                raise page.error
            if page.image is None:
                raise DocumentError(ErrorCode.INPUT_READ_FAILURE, "Input page contains no image.")
            if self.debug_dir is not None:
                try:
                    prepared.debug = DebugWriter(self.debug_dir, result.document_id)
                    self._debug_image(prepared.debug, "original", page.image, result)
                except (OSError, ValueError) as exc:
                    log_event(
                        "debug.initialize_failed",
                        level="ERROR",
                        exception=exc,
                        document_id=result.document_id,
                        code="debug_artifact_failure",
                    )
                    result.warnings.append("debug_artifact_failure")
            quality_start = time.perf_counter()
            result.processing.quality, warnings = assess_quality(page.image, self.settings.quality)
            result.warnings.extend(warnings)
            _add_timing(result.processing.timings_ms, "quality", quality_start)
            log_event(
                "quality.assessed",
                stage="preprocessing",
                document_id=result.document_id,
                count=len(warnings),
                duration_ms=result.processing.timings_ms["quality"],
            )
            for warning in warnings:
                log_event(
                    "quality.warning",
                    level="WARNING",
                    stage="preprocessing",
                    document_id=result.document_id,
                    warning=warning,
                )
            template, aligned = self._choose_template(page, result)
            config = template.config
            result.document = DocumentInfo(
                type=config.document_type,
                version=config.version,
                side=config.side,
                template_id=config.template_id,
            )
            result.processing.alignment = "skipped" if self.alignment == "skip" else "passed"
            result.processing.alignment_score = aligned.score
            if self.alignment == "skip":
                _warning(result, "alignment_not_verified", stage="preprocessing")
            if (
                aligned.source_width < self.settings.quality.min_width
                or aligned.source_height < self.settings.quality.min_height
            ):
                _warning(result, "low_effective_resolution", stage="preprocessing")
            if not config.production_ready:
                _warning(result, "non_production_template", stage="preprocessing")
            self._debug_image(prepared.debug, "aligned", aligned.image, result)
            prepared.template = template
            prepared.aligned = aligned.image
            log_event(
                "alignment.completed",
                stage="preprocessing",
                document_id=result.document_id,
                template_id=config.template_id,
                status=result.processing.alignment,
                score=aligned.score,
            )
        except DocumentError as exc:
            if exc.code == ErrorCode.LOGGING_FAILURE:
                raise
            result.processing.errors.append(_error(exc))
            if exc.code == ErrorCode.DOCUMENT_ALIGNMENT_FAILURE:
                result.processing.alignment = "failed"
            result.processing.outcome = "failed"
            result.status = "failed"
            log_event(
                "page.prepare_failed",
                level="ERROR",
                exception=exc,
                stage="preprocessing",
                document_id=result.document_id,
                code=exc.code.value,
            )
        except Exception as exc:
            result.processing.errors.append(
                _error(DocumentError(ErrorCode.PROCESSING_FAILURE, "Page processing failed."))
            )
            result.processing.outcome = "failed"
            result.status = "failed"
            log_event(
                "page.prepare_failed",
                level="ERROR",
                exception=exc,
                stage="preprocessing",
                document_id=result.document_id,
                code=ErrorCode.PROCESSING_FAILURE.value,
            )
        finally:
            result.processing.duration_ms = round(page.load_ms + _duration(start), 3)
        return prepared

    def _field(
        self,
        image: np.ndarray | None,
        name: str,
        field: FieldConfig,
        language: str,
        result: DocumentResult,
        debug: DebugWriter | None,
        *,
        prepared_crop: np.ndarray | None = None,
        prepared_primary: np.ndarray | None = None,
        prepared_operations: list[str] | None = None,
    ) -> FieldResult:
        """Run OCR/validation; staged runs can supply exactly the saved preprocessed crop."""
        timings = result.processing.timings_ms
        if field.text_layout == "multiline" and not getattr(
            self.engine, "supports_multiline", True
        ):
            error = _error(
                DocumentError(
                    ErrorCode.OCR_FAILURE,
                    "Hezar CRNN requires a single-line field; segment multiline text before recognition.",
                )
            )
            log_event(
                "field.unsupported_layout",
                level="ERROR",
                stage="processing",
                document_id=result.document_id,
                field=name,
                code=error.code,
            )
            return FieldResult(
                attempts=[Attempt(number=0, kind="primary", error=error)], error=error
            )
        start = time.perf_counter()
        try:
            if prepared_crop is not None:
                crop = prepared_crop
            elif image is not None:
                crop = crop_field(image, field)
            else:
                raise ValueError("missing prepared crop")
        except Exception as exc:
            if isinstance(exc, DocumentError) and exc.code == ErrorCode.LOGGING_FAILURE:
                raise
            error = _error(
                DocumentError(
                    ErrorCode.ROI_EXTRACTION_FAILURE, "Field crop could not be extracted."
                )
            )
            log_event(
                "field.crop_failed",
                level="ERROR",
                exception=exc,
                stage="preprocessing",
                document_id=result.document_id,
                field=name,
                code=error.code,
            )
            return FieldResult(
                attempts=[Attempt(number=0, kind="primary", error=error)], error=error
            )
        finally:
            _add_timing(timings, "roi", start)
        log_event(
            "field.cropped",
            stage="preprocessing",
            document_id=result.document_id,
            field=name,
            duration_ms=_duration(start),
        )
        self._debug_image(debug, f"{name}_original", crop, result)
        threshold = (
            field.min_ocr_confidence
            if field.min_ocr_confidence is not None
            else self.settings.review.min_ocr_confidence
        )
        attempts: list[Attempt] = []
        profiles = [field.preprocessing] + field.retry_preprocessing[
            : self.settings.fallback.max_retries_per_field
        ]
        for index, profile in enumerate(profiles):
            if index:
                best_so_far = max(attempts, key=_attempt_rank)
                should_retry = (
                    best_so_far.error is not None
                    or best_so_far.validation == "failed"
                    or (
                        bool(best_so_far.value)
                        and (
                            best_so_far.ocr_confidence is None
                            or best_so_far.ocr_confidence < threshold
                        )
                    )
                )
                if not should_retry:
                    break
                result.processing.fallback_attempts += 1
            fallback_start = time.perf_counter()
            attempt = Attempt(number=index, kind="primary" if index == 0 else "fallback")
            attempts.append(attempt)
            log_event(
                "field.attempt_started",
                stage="processing",
                document_id=result.document_id,
                field=name,
                attempt=index,
            )
            pre_start = time.perf_counter()
            try:
                if index == 0 and prepared_primary is not None:
                    processed, operations = prepared_primary, list(prepared_operations or [])
                else:
                    processed, operations = preprocess(crop, profile, result.warnings)
                attempt.preprocessing = operations
            except Exception as exc:
                if isinstance(exc, DocumentError) and exc.code == ErrorCode.LOGGING_FAILURE:
                    raise
                attempt.error = _error(
                    DocumentError(ErrorCode.ROI_EXTRACTION_FAILURE, "Field preprocessing failed.")
                )
                log_event(
                    "field.preprocessing_failed",
                    level="ERROR",
                    exception=exc,
                    stage="preprocessing",
                    document_id=result.document_id,
                    field=name,
                    attempt=index,
                    code=attempt.error.code,
                )
                _add_timing(timings, "preprocessing", pre_start)
                if index:
                    _add_timing(timings, "fallback", fallback_start)
                continue
            _add_timing(timings, "preprocessing", pre_start)
            log_event(
                "field.preprocessed",
                stage="preprocessing",
                document_id=result.document_id,
                field=name,
                attempt=index,
                operations=operations,
                duration_ms=_duration(pre_start),
            )
            self._debug_image(debug, f"{name}_attempt{index}", processed, result)
            ocr_start = time.perf_counter()
            try:
                recognized = self.engine.recognize(
                    processed, language=field.ocr_language or language, profile=field.profile
                )
                if (
                    not isinstance(recognized, OCRResult)
                    or not isinstance(recognized.text, str)
                    or len(recognized.text) > 4096
                ):
                    raise ValueError("invalid OCR result")
                confidence = recognized.confidence
                if confidence is not None:
                    confidence = float(confidence)
                    if not np.isfinite(confidence) or not 0 <= confidence <= 1:
                        confidence = None
                attempt.raw_text = recognized.text
                attempt.ocr_confidence = confidence
            except DocumentError as exc:
                if exc.code == ErrorCode.LOGGING_FAILURE:
                    raise
                safe_messages = {
                    MODEL_DIR_ERROR,
                    MODEL_INIT_ERROR,
                    "The configured OCR language is not supported by this engine.",
                }
                message = (
                    exc.message
                    if exc.code == ErrorCode.OCR_FAILURE and exc.message in safe_messages
                    else "OCR failed for this field."
                )
                attempt.error = _error(DocumentError(ErrorCode.OCR_FAILURE, message))
                log_event(
                    "field.ocr_failed",
                    level="ERROR",
                    exception=exc,
                    stage="processing",
                    document_id=result.document_id,
                    field=name,
                    attempt=index,
                    code=attempt.error.code,
                )
            except Exception as exc:
                attempt.error = _error(
                    DocumentError(ErrorCode.OCR_FAILURE, "OCR failed for this field.")
                )
                log_event(
                    "field.ocr_failed",
                    level="ERROR",
                    exception=exc,
                    stage="processing",
                    document_id=result.document_id,
                    field=name,
                    attempt=index,
                    code=attempt.error.code,
                )
            finally:
                _add_timing(timings, "ocr", ocr_start)
            if attempt.error is None:
                log_event(
                    "field.ocr_completed",
                    stage="processing",
                    document_id=result.document_id,
                    field=name,
                    attempt=index,
                    score=attempt.ocr_confidence,
                    duration_ms=_duration(ocr_start),
                )
                validation_start = time.perf_counter()
                try:
                    attempt.value, attempt.transformations = normalize_text(
                        attempt.raw_text or "", field.normalization
                    )
                    attempt.validation, attempt.validation_errors = validate(
                        attempt.value, field.validation
                    )
                    log_event(
                        "field.validated",
                        level="WARNING" if attempt.validation == "failed" else "INFO",
                        stage="processing",
                        document_id=result.document_id,
                        field=name,
                        attempt=index,
                        validation=attempt.validation,
                        score=attempt.ocr_confidence,
                        reason=attempt.validation_errors,
                        duration_ms=_duration(validation_start),
                    )
                except DocumentError as exc:
                    if exc.code == ErrorCode.LOGGING_FAILURE:
                        raise
                    attempt.error = _error(
                        DocumentError(
                            ErrorCode.PROCESSING_FAILURE,
                            "Field normalization or validation failed.",
                        )
                    )
                    log_event(
                        "field.validation_failed",
                        level="ERROR",
                        exception=exc,
                        stage="processing",
                        document_id=result.document_id,
                        field=name,
                        attempt=index,
                        code=attempt.error.code,
                    )
                except Exception as exc:
                    attempt.error = _error(
                        DocumentError(
                            ErrorCode.PROCESSING_FAILURE,
                            "Field normalization or validation failed.",
                        )
                    )
                    log_event(
                        "field.validation_failed",
                        level="ERROR",
                        exception=exc,
                        stage="processing",
                        document_id=result.document_id,
                        field=name,
                        attempt=index,
                        code=attempt.error.code,
                    )
                finally:
                    _add_timing(timings, "validation", validation_start)
            if index:
                _add_timing(timings, "fallback", fallback_start)
        best = max(attempts, key=_attempt_rank)
        has_value = bool(best.value)
        uncalibrated = (
            has_value
            and not getattr(self.engine, "confidence_calibrated", True)
            and not self.settings.review.allow_uncalibrated_ocr
        )
        latin_unsupported = field.profile == "alphanumeric" and not getattr(
            self.engine, "supports_latin_letters", True
        )
        layout_uncertain = field.text_layout == "unknown" and not getattr(
            self.engine, "supports_multiline", True
        )
        if layout_uncertain:
            _warning(result, "ocr_line_layout_unverified", stage="processing", field=name)
        if uncalibrated:
            _warning(result, "ocr_score_uncalibrated", stage="processing", field=name)
        if latin_unsupported:
            _warning(result, "ocr_latin_characters_unsupported", stage="processing", field=name)
        needs_review = (
            best.error is not None
            or best.validation == "failed"
            or (has_value and best.validation != "passed")
            or (has_value and (best.ocr_confidence is None or best.ocr_confidence < threshold))
            or (field.validation.required and not has_value)
            or uncalibrated
            or latin_unsupported
            or layout_uncertain
        )
        log_event(
            "field.completed",
            stage="processing",
            document_id=result.document_id,
            field=name,
            status="needs_review" if needs_review else "passed",
            validation=best.validation,
            attempt=best.number,
            score=best.ocr_confidence,
        )
        return FieldResult(
            raw_text=best.raw_text,
            value=best.value,
            ocr_confidence=best.ocr_confidence,
            validation=best.validation,
            validation_errors=best.validation_errors,
            transformations=best.transformations,
            review_required=bool(needs_review),
            selected_attempt=best.number,
            attempts=attempts,
            error=best.error,
        )

    def finalize_page(self, result: DocumentResult) -> DocumentResult:
        """Apply the same review and partial-failure policy to normal and staged runs."""
        failed_fields = [field for field in result.fields.values() if field.error is not None]
        if failed_fields:
            result.processing.outcome = (
                "failed" if len(failed_fields) == len(result.fields) else "partial_failure"
            )
            for code in sorted({field.error.code for field in failed_fields if field.error}):
                result.processing.errors.append(
                    ErrorInfo(code=code, message="At least one field could not be processed.")
                )
        else:
            result.processing.outcome = "completed"
        if result.processing.outcome == "failed":
            result.status = "failed"
        else:
            uncertain = bool(
                result.warnings
                or failed_fields
                or any(item.review_required for item in result.fields.values())
            )
            uncertain |= not any(bool(item.value) for item in result.fields.values())
            score = result.processing.alignment_score
            uncertain |= score is not None and score < self.settings.review.min_alignment_score
            uncertain |= result.processing.template_selection == "automatic" and (
                result.processing.template_match_score is None
                or result.processing.template_match_score < self.settings.review.min_template_score
            )
            result.status = "needs_review" if uncertain else "accepted"
        log_event(
            "page.completed",
            level="ERROR" if result.status == "failed" else "INFO",
            stage="processing",
            document_id=result.document_id,
            status=result.status,
            duration_ms=result.processing.duration_ms,
            count=result.processing.fallback_attempts,
        )
        return result

    def process_page(self, page: InputPage) -> DocumentResult:
        start = time.perf_counter()
        prepared = self.prepare_page(page)
        result = prepared.result
        if prepared.aligned is None or prepared.template is None:
            return result
        try:
            extraction_start = time.perf_counter()
            for name, field in prepared.template.config.fields.items():
                result.fields[name] = self._field(
                    prepared.aligned,
                    name,
                    field,
                    prepared.template.config.ocr_language,
                    result,
                    prepared.debug,
                )
            _add_timing(result.processing.timings_ms, "extraction", extraction_start)
            result.processing.duration_ms = round(page.load_ms + _duration(start), 3)
            return self.finalize_page(result)
        except DocumentError as exc:
            if exc.code == ErrorCode.LOGGING_FAILURE:
                raise
            result.processing.errors.append(_error(exc))
            result.processing.outcome = "failed"
            result.status = "failed"
            log_event(
                "page.failed",
                level="ERROR",
                exception=exc,
                stage="processing",
                document_id=result.document_id,
                code=exc.code.value,
            )
        except Exception as exc:
            result.processing.errors.append(
                _error(DocumentError(ErrorCode.PROCESSING_FAILURE, "Page processing failed."))
            )
            result.processing.outcome = "failed"
            result.status = "failed"
            log_event(
                "page.failed",
                level="ERROR",
                exception=exc,
                stage="processing",
                document_id=result.document_id,
                code=ErrorCode.PROCESSING_FAILURE.value,
            )
        finally:
            result.processing.duration_ms = round(page.load_ms + _duration(start), 3)
        return result
