import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from document_ocr.errors import DocumentError, ErrorCode
from document_ocr.observability import configure_logging, log_event


def _events(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_logs_are_append_only_private_and_sanitized(tmp_path):
    directory = tmp_path / "audit"
    path = configure_logging(directory)
    try:
        raise RuntimeError("DO NOT STORE private-name.png and OCR 123456789")
    except RuntimeError as exc:
        log_event(
            "test.failure",
            level="ERROR",
            exception=exc,
            stage="processing",
            document_id="a" * 32,
            field="name",
            code="ocr_failure",
            arbitrary="secret",
        )
    original_id = _events(path)[0]["run_id"]
    configure_logging(directory)
    log_event("test.complete", status="passed")
    events = _events(path)
    assert (
        len(events) == 2
        and events[0]["run_id"] == original_id
        and events[1]["run_id"] != original_id
    )
    assert events[0]["exceptions"][0]["type"] == "RuntimeError"
    assert (
        events[0]["exceptions"][0]["frames"][-1]["function"]
        == "test_logs_are_append_only_private_and_sanitized"
    )
    contents = path.read_text()
    assert (
        "DO NOT STORE" not in contents
        and "private-name.png" not in contents
        and "123456789" not in contents
    )
    assert "arbitrary" not in events[0]
    assert os.stat(directory).st_mode & 0o777 == 0o700
    assert os.stat(path).st_mode & 0o777 == 0o600


def test_simultaneous_log_events_are_valid_json_lines(tmp_path):
    path = configure_logging(tmp_path / "audit")
    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(lambda i: log_event("parallel.test", count=i), range(100)))
    events = _events(path)
    assert len(events) == 100 and {event["count"] for event in events} == set(range(100))


def test_rejects_symlink_log_directory_and_file(tmp_path):
    real = tmp_path / "real"
    real.mkdir(mode=0o700)
    alias = tmp_path / "alias"
    alias.symlink_to(real, target_is_directory=True)
    with pytest.raises(DocumentError) as error:
        configure_logging(alias)
    assert error.value.code == ErrorCode.LOGGING_FAILURE
    secret = tmp_path / "secret"
    secret.write_text("keep intact")
    (real / "document-ocr.jsonl").symlink_to(secret)
    with pytest.raises(DocumentError):
        configure_logging(real)
    assert secret.read_text() == "keep intact"


def test_rejects_existing_non_private_directories_without_changing_them(tmp_path):
    existing = tmp_path / "shared"
    existing.mkdir(mode=0o755)
    os.chmod(existing, 0o755)
    with pytest.raises(DocumentError):
        configure_logging(existing)
    assert os.stat(existing).st_mode & 0o777 == 0o755
    assert not (existing / "document-ocr.jsonl").exists()


def test_invalid_event_or_level_is_not_written(tmp_path):
    path = configure_logging(tmp_path / "audit")
    with pytest.raises(ValueError):
        log_event("event with arbitrary text")
    with pytest.raises(ValueError):
        log_event("valid", level="invalid")
    assert Path(path).read_text() == ""


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="named pipes are unavailable")
def test_fifo_log_target_is_rejected_without_blocking(tmp_path):
    directory = tmp_path / "audit"
    directory.mkdir(mode=0o700)
    os.mkfifo(directory / "document-ocr.jsonl", mode=0o600)
    with pytest.raises(DocumentError) as error:
        configure_logging(directory)
    assert error.value.code == ErrorCode.LOGGING_FAILURE
