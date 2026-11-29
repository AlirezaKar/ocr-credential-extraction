"""Independent preprocessing, single-crop recognition, and evaluator diagnostics."""

import time
import uuid
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from document_ocr.config import Settings
from document_ocr.errors import DocumentError, ErrorCode
from document_ocr.evaluation import TruthManifest, evaluate
from document_ocr.imaging.roi import crop_field, preprocess
from document_ocr.input.loader import iter_pages, load_document
from document_ocr.observability import log_event
from document_ocr.ocr.base import OCREngine
from document_ocr.pipeline import DocumentPipeline
from document_ocr.schemas.output import DocumentInfo, DocumentResult, FieldResult, Source
from document_ocr.templates.registry import TemplateRegistry
from document_ocr.templates.schema import FieldConfig


def _milliseconds(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 3)


def _size(image) -> dict[str, int]:
    return {"width": int(image.shape[1]), "height": int(image.shape[0])}


def preprocess_pages(
    pipeline: DocumentPipeline, inputs: Iterable[str | Path]
) -> Iterator[dict[str, Any]]:
    """Run exactly the normal input/alignment/crop/primary-preprocessing path, without OCR."""
    for page in iter_pages(inputs, pipeline.settings):
        start = time.perf_counter()
        prepared = pipeline.prepare_page(page)
        result = prepared.result
        fields: dict[str, Any] = {}
        if prepared.template is not None and prepared.aligned is not None:
            for name, config in prepared.template.config.fields.items():
                item: dict[str, Any] = {"status": "failed"}
                fields[name] = item
                field_start = time.perf_counter()
                try:
                    crop = crop_field(prepared.aligned, config)
                    processed, operations = preprocess(crop, config.preprocessing, result.warnings)
                    item.update(
                        {
                            "status": "passed",
                            "crop_size": _size(crop),
                            "processed_size": _size(processed),
                            "operations": operations,
                        }
                    )
                    if prepared.debug is not None:
                        original_saved = pipeline._debug_image(
                            prepared.debug, f"{name}_original", crop, result
                        )
                        processed_saved = pipeline._debug_image(
                            prepared.debug, f"{name}_attempt0", processed, result
                        )
                        if original_saved and processed_saved:
                            item["processed_artifact"] = (
                                f"dococr-{result.document_id}/{name}_attempt0.png"
                            )
                        else:
                            item["status"] = "failed"
                            item["error"] = {
                                "code": "debug_artifact_failure",
                                "message": "Debug crop could not be written.",
                            }
                    log_event(
                        "diagnostic.field_preprocessed",
                        stage="preprocessing",
                        document_id=result.document_id,
                        field=name,
                        status=item["status"],
                        operations=operations,
                        duration_ms=_milliseconds(field_start),
                    )
                except Exception as exc:
                    if isinstance(exc, DocumentError) and exc.code == ErrorCode.LOGGING_FAILURE:
                        raise
                    item["status"] = "failed"
                    item["error"] = {
                        "code": ErrorCode.ROI_EXTRACTION_FAILURE.value,
                        "message": "Field crop or preprocessing failed.",
                    }
                    log_event(
                        "diagnostic.field_preprocess_failed",
                        level="ERROR",
                        exception=exc,
                        stage="preprocessing",
                        document_id=result.document_id,
                        field=name,
                        code=ErrorCode.ROI_EXTRACTION_FAILURE.value,
                    )
        failed = (
            bool(result.processing.errors)
            or "debug_artifact_failure" in result.warnings
            or not fields
            or any(item["status"] == "failed" for item in fields.values())
        )
        status = "failed" if failed else "passed"
        duration = round(page.load_ms + _milliseconds(start), 3)
        log_event(
            "diagnostic.preprocessing_completed",
            level="ERROR" if failed else "INFO",
            stage="preprocessing",
            document_id=result.document_id,
            status=status,
            count=len(fields),
            duration_ms=duration,
        )
        yield {
            "stage": "preprocessing",
            "status": status,
            "document_id": result.document_id,
            "source": result.source.model_dump(mode="json"),
            "document": result.document.model_dump(mode="json") if result.document else None,
            "alignment": result.processing.alignment,
            "alignment_score": result.processing.alignment_score,
            "quality": result.processing.quality.model_dump(mode="json")
            if result.processing.quality
            else None,
            "warnings": result.warnings,
            "fields": fields,
            "errors": [error.model_dump(mode="json") for error in result.processing.errors],
            "duration_ms": duration,
        }


def process_crop(
    path: str | Path,
    engine: OCREngine,
    settings: Settings,
    *,
    profile: str = "persian_text",
    field: FieldConfig | None = None,
    field_name: str = "crop",
) -> dict[str, Any]:
    """Test recognition on one already-cropped, single-line image; no template/alignment needed.

    A provided field contributes its normal normalization and validation rules. The image
    is treated as the primary preprocessed crop and fallback attempts are not run.
    """
    start = time.perf_counter()
    document_id = uuid.uuid4().hex
    log_event(
        "diagnostic.processing_started",
        stage="processing",
        document_id=document_id,
        field=field_name,
    )
    if Path(path).suffix.lower() not in {".png", ".jpg", ".jpeg"}:
        exc = DocumentError(
            ErrorCode.UNSUPPORTED_FILE_TYPE,
            "The processing test requires a single PNG or JPEG crop.",
        )
        log_event(
            "diagnostic.processing_failed",
            level="ERROR",
            exception=exc,
            stage="processing",
            document_id=document_id,
            field=field_name,
            code=exc.code.value,
        )
        return {
            "stage": "processing",
            "status": "failed",
            "document_id": document_id,
            "error": {"code": exc.code.value, "message": exc.message},
        }
    page = next(load_document(path, settings))
    if page.error is not None or page.image is None:
        exc = page.error or DocumentError(ErrorCode.INPUT_READ_FAILURE, "Crop could not be loaded.")
        log_event(
            "diagnostic.processing_failed",
            level="ERROR",
            exception=exc,
            stage="processing",
            document_id=document_id,
            field=field_name,
            code=exc.code.value,
        )
        return {
            "stage": "processing",
            "status": "failed",
            "document_id": document_id,
            "error": {"code": exc.code.value, "message": exc.message},
        }
    if field is None:
        height, width = page.image.shape[:2]
        field = FieldConfig(roi=(0, 0, width, height), profile=profile, text_layout="single_line")
    else:
        field = field.model_copy(update={"retry_preprocessing": []})
    result = DocumentResult(
        document_id=document_id, source=Source(filename=page.filename, page_number=1)
    )
    pipeline = DocumentPipeline(
        TemplateRegistry([]), engine, template_id="diagnostic", settings=settings
    )
    recognized = pipeline._field(
        None,
        field_name,
        field,
        "fa",
        result,
        None,
        prepared_crop=page.image,
        prepared_primary=page.image,
        prepared_operations=[],
    )
    status = "failed" if recognized.error else "passed"
    log_event(
        "diagnostic.processing_completed",
        level="ERROR" if recognized.error else "INFO",
        stage="processing",
        document_id=document_id,
        field=field_name,
        status=status,
        validation=recognized.validation,
        duration_ms=_milliseconds(start),
    )
    return {
        "stage": "processing",
        "status": status,
        "document_id": document_id,
        "source": result.source.model_dump(mode="json"),
        "field": field_name,
        "result": recognized.model_dump(mode="json"),
        "warnings": result.warnings,
        "duration_ms": _milliseconds(start),
    }


def evaluation_self_test() -> dict[str, Any]:
    """Exercise metrics with a built-in fictional match and mismatch, without OCR or files."""
    log_event("diagnostic.evaluation_started", stage="evaluation")
    manifest = TruthManifest.model_validate(
        {
            "dataset": "built_in_self_test",
            "samples": [
                {
                    "filename": "fictional.png",
                    "template_id": "fictional",
                    "condition": "synthetic",
                    "fields": {"name": "نمونه", "number": "42"},
                }
            ],
        }
    )
    result = DocumentResult(
        document_id="self_test",
        source=Source(filename="fictional.png", page_number=1),
        document=DocumentInfo(type="fictional", version="1", template_id="fictional"),
        status="needs_review",
        fields={"name": FieldResult(value="نمونه"), "number": FieldResult(value="43")},
    )
    report = evaluate(manifest, [result])
    exact = report["overall"]["exact_field_match"]
    cer = report["overall"]["character_error_rate"]
    if (
        exact["matched"] != 1
        or exact["total"] != 2
        or cer["edits"] != 1
        or cer["reference_characters"] != 7
    ):
        exc = DocumentError(ErrorCode.PROCESSING_FAILURE, "The evaluation self-test failed.")
        log_event(
            "diagnostic.evaluation_failed",
            level="ERROR",
            exception=exc,
            stage="evaluation",
            code=exc.code.value,
        )
        raise exc
    log_event("diagnostic.evaluation_completed", stage="evaluation", status="passed", total=1)
    return {
        "stage": "evaluation",
        "status": "passed",
        "fixture": "built_in_synthetic",
        "report": report,
    }
