"""Append-only, privacy-conscious diagnostic events for CLI and library use.

No OCR text, input filenames, exception messages, or document images are logged.
"""

import json
import math
import os
import re
import stat
import threading
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from document_ocr.errors import DocumentError, ErrorCode

_LOCK = threading.RLock()
_FD: int | None = None
_RUN_ID: str | None = None
_ALLOWED = {
    "command",
    "stage",
    "status",
    "document_id",
    "field",
    "template_id",
    "code",
    "warning",
    "validation",
    "attempt",
    "duration_ms",
    "score",
    "count",
    "total",
    "accepted",
    "needs_review",
    "failed",
    "operations",
    "reason",
    "engine",
    "page_number",
}
_TOKEN = re.compile(r"[a-zA-Z0-9_.-]{1,100}\Z")


def configure_logging(directory: str | Path | None = None) -> Path:
    """Use a private append-only JSONL file, starting a new run identifier."""
    global _FD, _RUN_ID
    root = Path(directory or os.environ.get("DOC_OCR_LOG_DIR") or "logs").expanduser()
    fd = None
    try:
        if root.is_symlink():
            raise OSError("log directory is a symlink")
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Never chmod an existing arbitrary directory such as /tmp or the repo root.
        if not root.is_dir() or stat.S_IMODE(root.stat().st_mode) & 0o077:
            raise OSError("log directory must not be accessible to group or others")
        path = root / "document-ocr.jsonl"
        if path.is_symlink():
            raise OSError("log file is a symlink")
        flags = (
            os.O_WRONLY
            | os.O_CREAT
            | os.O_APPEND
            | getattr(os, "O_NOFOLLOW", 0)
            | getattr(os, "O_NONBLOCK", 0)
        )
        fd = os.open(path, flags, 0o600)
        file_stat = os.fstat(fd)
        if not stat.S_ISREG(file_stat.st_mode) or file_stat.st_nlink != 1:
            raise OSError("log target is not a private regular file")
        os.fchmod(fd, 0o600)
    except OSError as exc:
        if fd is not None:
            os.close(fd)
        raise DocumentError(
            ErrorCode.LOGGING_FAILURE,
            "The log directory or file could not be opened privately. Use a private writable directory.",
        ) from exc
    with _LOCK:
        previous = _FD
        _FD = fd
        _RUN_ID = uuid.uuid4().hex
        if previous is not None:
            os.close(previous)
    return path


def _safe_token(value: Any) -> str | None:
    value = str(value)
    return value if _TOKEN.fullmatch(value) else None


def _exception_details(exc: BaseException) -> list[dict[str, Any]]:
    """Keep exception types and code locations, never messages, arguments or locals."""
    chain = []
    visited: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in visited and len(chain) < 4:
        visited.add(id(current))
        frames = []
        for frame in traceback.extract_tb(current.__traceback__, limit=8):
            filename = _safe_token(Path(frame.filename).name)
            function = _safe_token(frame.name)
            if filename and function:
                frames.append({"file": filename, "function": function, "line": frame.lineno})
        chain.append({"type": _safe_token(type(current).__name__) or "Exception", "frames": frames})
        current = current.__cause__ or (
            None if current.__suppress_context__ else current.__context__
        )
    return chain


def log_event(
    event: str, *, level: str = "INFO", exception: BaseException | None = None, **details: Any
) -> None:
    """Write a structured event; arbitrary strings and OCR content are not accepted."""
    global _FD
    if not _TOKEN.fullmatch(event) or level not in {"DEBUG", "INFO", "WARNING", "ERROR"}:
        raise ValueError("invalid log event")
    with _LOCK:
        if _FD is None:
            configure_logging()
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": level,
            "event": event,
            "run_id": _RUN_ID,
        }
        for key, value in details.items():
            if key not in _ALLOWED or value is None:
                continue
            if isinstance(value, bool) or isinstance(value, int):
                payload[key] = value
            elif isinstance(value, float) and math.isfinite(value):
                payload[key] = round(value, 4)
            elif isinstance(value, str):
                token = _safe_token(value)
                if token:
                    payload[key] = token
            elif isinstance(value, (list, tuple)):
                tokens = [_safe_token(item) for item in value[:20]]
                payload[key] = [token for token in tokens if token]
        if exception is not None:
            payload["exceptions"] = _exception_details(exception)
        data = (json.dumps(payload, ensure_ascii=True, separators=(",", ":")) + "\n").encode(
            "utf-8"
        )
        try:
            # One O_APPEND write makes each event atomic across ordinary processes.
            if os.write(_FD, data) != len(data):
                raise OSError("partial log write")
        except OSError as exc:
            raise DocumentError(
                ErrorCode.LOGGING_FAILURE, "A diagnostic event could not be written."
            ) from exc
