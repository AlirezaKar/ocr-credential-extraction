"""Command-line interface; stdout is reserved for structured JSON output."""

import argparse
import json
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TextIO

from pydantic import ValidationError

from document_ocr.config import Settings
from document_ocr.diagnostics import evaluation_self_test, preprocess_pages, process_crop
from document_ocr.errors import DocumentError, ErrorCode
from document_ocr.evaluation import TruthManifest, evaluate, read_results
from document_ocr.imaging.debug import prune_debug
from document_ocr.observability import configure_logging, log_event
from document_ocr.ocr.hezar import HezarOCREngine
from document_ocr.pipeline import DocumentPipeline
from document_ocr.schemas.output import BatchSummary
from document_ocr.templates.registry import TemplateRegistry

_WINDOWS = os.name == "nt"


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


@contextmanager
def _output(path: str | None) -> Iterator[TextIO]:
    if path is None or path == "-":
        yield sys.stdout
        return
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Never overwrite an existing document, result, or symlink.
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(target, flags, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        yield stream


def _load_settings(path: str | None) -> Settings:
    if path is None:
        return Settings()
    try:
        settings_path = Path(path)
        if settings_path.stat().st_size > 1_000_000:
            raise ValueError("settings are too large")
        return Settings.model_validate_json(settings_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, ValidationError) as exc:
        raise DocumentError(
            ErrorCode.INVALID_CONFIGURATION, "Runtime settings are invalid or unreadable."
        ) from exc


def _make_pipeline(args: argparse.Namespace, engine) -> DocumentPipeline:
    return DocumentPipeline(
        TemplateRegistry.load(args.templates),
        engine,
        template_id=args.template,
        automatic=args.auto,
        alignment=args.alignment,
        settings=_load_settings(args.settings),
        debug_dir=args.debug_dir,
        debug_retention_days=args.debug_retention_days,
    )


def _extract(args: argparse.Namespace) -> int:
    pipeline = _make_pipeline(args, HezarOCREngine(args.model_dir))
    summary = BatchSummary()
    with _output(args.output) as stream:
        if args.format == "json":
            stream.write('{"schema_version":"0.2","results":[')
        first = True
        for result in pipeline.process(args.inputs):
            summary.add(result)
            if args.format == "jsonl":
                stream.write(
                    _json({"kind": "result", "result": result.model_dump(mode="json")}) + "\n"
                )
            else:
                if not first:
                    stream.write(",")
                stream.write(result.model_dump_json())
                first = False
        if args.format == "jsonl":
            stream.write(
                _json({"kind": "summary", "summary": summary.model_dump(mode="json")}) + "\n"
            )
        else:
            stream.write('],"summary":' + summary.model_dump_json() + "}\n")
        stream.flush()
    log_event(
        "batch.completed",
        stage="processing",
        total=summary.total,
        accepted=summary.accepted,
        needs_review=summary.needs_review,
        failed=summary.failed,
    )
    if summary.failed:
        return 1
    if summary.needs_review:
        return 2
    return 0


def _list_templates(args: argparse.Namespace) -> int:
    registry = TemplateRegistry.load(args.templates)
    templates = []
    for entry in registry.list():
        c = entry.config
        templates.append(
            {
                "template_id": c.template_id,
                "document_type": c.document_type,
                "version": c.version,
                "side": c.side,
                "description": c.description,
                "production_ready": c.production_ready,
                "reference_width": c.reference_width,
                "reference_height": c.reference_height,
                "allowed_inputs": c.allowed_inputs,
                "automatic_matching_available": entry.reference is not None,
                "fields": list(c.fields),
            }
        )
    with _output(args.output) as stream:
        stream.write(_json({"templates": templates}) + "\n")
    return 0


def _evaluation_report(args: argparse.Namespace) -> dict:
    log_event("evaluation.started", stage="evaluation")
    try:
        manifest = TruthManifest.model_validate_json(Path(args.truth).read_text(encoding="utf-8"))
        report = evaluate(manifest, read_results(Path(args.results), args.results_format))
    except DocumentError:
        raise
    except (OSError, ValueError, KeyError, TypeError, ValidationError) as exc:
        raise DocumentError(
            ErrorCode.INVALID_CONFIGURATION, "Evaluation input is invalid or unreadable."
        ) from exc
    log_event(
        "evaluation.completed",
        stage="evaluation",
        status="passed",
        total=report["overall"]["samples"],
    )
    return report


def _evaluate(args: argparse.Namespace) -> int:
    report = _evaluation_report(args)
    with _output(args.output) as stream:
        stream.write(_json(report) + "\n")
    return 0


def _test_preprocessing(args: argparse.Namespace) -> int:
    class NoOCREngine:
        def recognize(self, image, *, language, profile):
            raise AssertionError("preprocessing must not call OCR")

    pipeline = _make_pipeline(args, NoOCREngine())
    summary = {"total": 0, "passed": 0, "failed": 0}
    with _output(args.output) as stream:
        stream.write('{"stage":"preprocessing","results":[')
        first = True
        for result in preprocess_pages(pipeline, args.inputs):
            if not first:
                stream.write(",")
            stream.write(_json(result))
            first = False
            summary["total"] += 1
            summary[result["status"]] += 1
        stream.write('],"summary":' + _json(summary) + "}\n")
        stream.flush()
    log_event(
        "diagnostic.preprocessing_batch_completed",
        stage="preprocessing",
        total=summary["total"],
        failed=summary["failed"],
    )
    return 1 if summary["failed"] else 0


def _test_processing(args: argparse.Namespace) -> int:
    if bool(args.template) != bool(args.field):
        raise DocumentError(ErrorCode.INVALID_CONFIGURATION, "Use --template and --field together.")
    if args.template and args.profile:
        raise DocumentError(
            ErrorCode.INVALID_CONFIGURATION,
            "A template field supplies the profile; omit --profile.",
        )
    field = None
    if args.template:
        template = TemplateRegistry.load(args.templates).get(args.template)
        try:
            field = template.config.fields[args.field]
        except KeyError as exc:
            raise DocumentError(
                ErrorCode.INVALID_CONFIGURATION,
                "The specified field is not in the selected template.",
            ) from exc
    elif args.templates:
        raise DocumentError(
            ErrorCode.INVALID_CONFIGURATION, "--templates requires --template and --field."
        )
    result = process_crop(
        args.crop,
        HezarOCREngine(args.model_dir),
        _load_settings(args.settings),
        profile=args.profile or "persian_text",
        field=field,
        field_name=args.field or "crop",
    )
    with _output(args.output) as stream:
        stream.write(_json(result) + "\n")
    return 1 if result["status"] == "failed" else 0


def _test_evaluation(args: argparse.Namespace) -> int:
    if bool(args.truth) != bool(args.results):
        raise DocumentError(ErrorCode.INVALID_CONFIGURATION, "Use --truth and --results together.")
    if args.truth:
        result = {
            "stage": "evaluation",
            "status": "passed",
            "fixture": None,
            "report": _evaluation_report(args),
        }
    else:
        result = evaluation_self_test()
    with _output(args.output) as stream:
        stream.write(_json(result) + "\n")
    return 0


def _cleanup(args: argparse.Namespace) -> int:
    try:
        count = prune_debug(Path(args.debug_dir), args.older_than_days)
    except (OSError, ValueError) as exc:
        raise DocumentError(
            ErrorCode.INVALID_CONFIGURATION, "Debug cleanup could not be completed safely."
        ) from exc
    with _output(args.output) as stream:
        stream.write(_json({"deleted_debug_directories": count}) + "\n")
    log_event("debug.cleanup_completed", count=count)
    return 0


def _log_option(parser: argparse.ArgumentParser, *, root: bool = False) -> None:
    parser.add_argument(
        "--log-dir",
        default=None if root else argparse.SUPPRESS,
        help="Log directory (default: ./logs or DOC_OCR_LOG_DIR; Windows: secure its ACLs)",
    )


def _output_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--output", "-o", help="New output file (0600 on POSIX); default stdout")
    _log_option(parser)


def _page_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("inputs", nargs="+", help="Input document paths or directories")
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--template", help="Explicit template ID")
    selection.add_argument(
        "--auto", action="store_true", help="Identify among reference-backed known templates"
    )
    parser.add_argument(
        "--templates", help="Directory of template JSON files; defaults to the fictional example"
    )
    parser.add_argument("--settings", help="Optional JSON runtime thresholds")
    parser.add_argument(
        "--alignment",
        choices=("detect", "skip"),
        default="detect",
        help="Use skip ONLY for already-cropped, upright documents",
    )
    parser.add_argument(
        "--debug-dir", help="Opt in to saving sensitive original, aligned, and field images"
    )
    parser.add_argument(
        "--debug-retention-days",
        type=float,
        help="Prune older marked debug directories before processing",
    )


def _model_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--model-dir",
        default=os.environ.get("DOC_OCR_HEZAR_MODEL_DIR"),
        help="Trusted local hezarai/crnn-base-fa-v2 model directory",
    )


def _evaluation_options(parser: argparse.ArgumentParser, *, required: bool) -> None:
    parser.add_argument("--truth", required=required, help="Private ground-truth JSON manifest")
    parser.add_argument("--results", required=required, help="Extraction results JSON or JSONL")
    parser.add_argument("--results-format", choices=("json", "jsonl"), default="json")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="document-ocr",
        description="Local template-based OCR. Results do not verify identity or document authenticity.",
    )
    _log_option(parser, root=True)
    sub = parser.add_subparsers(dest="command", required=True)
    extract = sub.add_parser("extract", help="Process images, PDFs, or non-recursive directories")
    _page_options(extract)
    _model_option(extract)
    extract.add_argument("--format", choices=("json", "jsonl"), default="json")
    _output_option(extract)
    extract.set_defaults(handler=_extract)

    listing = sub.add_parser("list-templates", help="List configured template metadata")
    listing.add_argument("--templates")
    _output_option(listing)
    listing.set_defaults(handler=_list_templates)

    evaluation = sub.add_parser(
        "evaluate", help="Compute aggregate metrics against a private truth manifest"
    )
    _evaluation_options(evaluation, required=True)
    _output_option(evaluation)
    evaluation.set_defaults(handler=_evaluate)

    tests = sub.add_parser("test", help="Run one diagnostic stage independently")
    _log_option(tests)
    stages = tests.add_subparsers(dest="test_stage", required=True)
    preprocessing = stages.add_parser(
        "preprocess", help="Test loading, alignment, and field preprocessing; no OCR"
    )
    _page_options(preprocessing)
    _output_option(preprocessing)
    preprocessing.set_defaults(handler=_test_preprocessing)
    processing = stages.add_parser(
        "process", help="Test recognition on one already-cropped single line"
    )
    processing.add_argument("crop", help="PNG/JPEG of a single text line (not a full document)")
    processing.add_argument(
        "--profile", choices=("persian_text", "numeric", "alphanumeric", "date")
    )
    processing.add_argument(
        "--template", help="Use normalization and validation from this template"
    )
    processing.add_argument("--field", help="Field name; must be supplied with --template")
    processing.add_argument("--templates", help="Optional template directory")
    processing.add_argument("--settings", help="Optional JSON runtime thresholds")
    _model_option(processing)
    _output_option(processing)
    processing.set_defaults(handler=_test_processing)
    test_evaluation = stages.add_parser(
        "evaluate", help="Test evaluation with a built-in fixture or supplied files"
    )
    _evaluation_options(test_evaluation, required=False)
    _output_option(test_evaluation)
    test_evaluation.set_defaults(handler=_test_evaluation)

    cleanup = sub.add_parser(
        "cleanup-debug", help="Remove marked debug artifacts older than requested"
    )
    cleanup.add_argument("debug_dir")
    cleanup.add_argument("--older-than-days", type=float, required=True)
    _output_option(cleanup)
    cleanup.set_defaults(handler=_cleanup)
    return parser


def _parse_error_log_dir(argv: list[str]) -> str | None:
    # Use the requested location, if present, even when argparse rejects another argument.
    directory = None
    for index, arg in enumerate(argv):
        if arg.startswith("--log-dir="):
            directory = arg.partition("=")[2] or None
        elif arg == "--log-dir" and index + 1 < len(argv) and not argv[index + 1].startswith("-"):
            directory = argv[index + 1]
    return directory


def _write_error(args: argparse.Namespace, exc: DocumentError) -> int:
    payload = {"status": "failed", "error": {"code": exc.code.value, "message": exc.message}}
    try:
        with _output(getattr(args, "output", None)) as stream:
            stream.write(_json(payload) + "\n")
        return 1
    except (OSError, ValueError, TypeError):
        return _write_output_failure()


def _write_output_failure() -> int:
    try:
        sys.stderr.write(
            _json(
                {
                    "status": "failed",
                    "error": {
                        "code": ErrorCode.OUTPUT_SERIALIZATION_FAILURE.value,
                        "message": "Output could not be serialized or written.",
                    },
                }
            )
            + "\n"
        )
    except OSError:
        pass
    return 3


def main(argv: list[str] | None = None) -> int:
    if argv is None and _WINDOWS:
        # A redirected Windows console may default to a legacy code page that
        # cannot encode Persian. JSON on the CLI is UTF-8, including when piped.
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except (AttributeError, OSError, ValueError):
            pass
    arguments = list(sys.argv[1:] if argv is None else argv)
    try:
        args = build_parser().parse_args(arguments)
    except SystemExit as exc:
        if exc.code:
            try:
                configure_logging(_parse_error_log_dir(arguments))
                log_event(
                    "command.invalid_arguments",
                    level="ERROR",
                    code=ErrorCode.INVALID_CONFIGURATION.value,
                )
            except DocumentError:
                pass  # Argument parsing already reported an error; logging may itself be unavailable.
        raise
    logging_ready = False
    try:
        configure_logging(args.log_dir)
        logging_ready = True
        log_event("command.started", command=args.command, stage=getattr(args, "test_stage", None))
        code = args.handler(args)
        log_event(
            "command.completed",
            level="ERROR" if code == 1 else "INFO",
            command=args.command,
            stage=getattr(args, "test_stage", None),
            status={0: "passed", 1: "failed", 2: "needs_review"}.get(code, "failed"),
        )
        return code
    except DocumentError as exc:
        if logging_ready and exc.code != ErrorCode.LOGGING_FAILURE:
            try:
                log_event(
                    "command.failed",
                    level="ERROR",
                    exception=exc,
                    command=args.command,
                    stage=getattr(args, "test_stage", None),
                    code=exc.code.value,
                )
            except DocumentError as logging_error:
                return _write_error(args, logging_error)
        return _write_error(args, exc)
    except (OSError, ValueError, TypeError, OverflowError) as exc:
        if logging_ready:
            try:
                log_event(
                    "output.failed",
                    level="ERROR",
                    exception=exc,
                    command=args.command,
                    code=ErrorCode.OUTPUT_SERIALIZATION_FAILURE.value,
                )
            except DocumentError:
                pass
        return _write_output_failure()
    except Exception as exc:
        if logging_ready:
            try:
                log_event(
                    "command.failed",
                    level="ERROR",
                    exception=exc,
                    command=args.command,
                    code=ErrorCode.PROCESSING_FAILURE.value,
                )
            except DocumentError as logging_error:
                return _write_error(args, logging_error)
        return _write_error(
            args, DocumentError(ErrorCode.PROCESSING_FAILURE, "Command processing failed.")
        )
