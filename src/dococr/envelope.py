"""Envelope assembly (spec §10). One envelope per input image, one result per detected side."""
from __future__ import annotations
import datetime as _dt
import uuid
from . import SCHEMA_VERSION, __version__
from .config import output_policy


def now_iso() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def new_group_id() -> str:
    return uuid.uuid4().hex[:12]


def envelope(source: dict, results: list[dict], status: str = "ok",
             error: dict | None = None, group_id: str | None = None,
             timings: dict | None = None, warnings: list | None = None) -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "pipeline_version": __version__,
        "document_group_id": group_id or new_group_id(),
        "processed_at": now_iso(),
        "source": source,
        "status": status,
        "output_policy": {
            "canonical_script": output_policy().get("canonical_script", "fa"),
            "digits": "۰۱۲۳۴۵۶۷۸۹",
            "letters": "Persian (ك→ک, ي/ى→ی, ة→ه, أ/إ→ا, ئ→ی)",
            "raw_untouched": True,
            "value_ascii_companion": output_policy().get("include_ascii_companion", True),
        },
        "results": results,
        "warnings": warnings or [],
        "error": error,
        "timing_ms": timings or {},
    }
