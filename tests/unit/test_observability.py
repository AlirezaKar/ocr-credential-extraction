import json
import os
import stat
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

from document_ocr import observability
from document_ocr.errors import DocumentError, ErrorCode
from document_ocr.observability import close_logging, configure_logging, log_event


def _events(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_logs_are_append_only_and_sanitized(tmp_path):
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
        == "test_logs_are_append_only_and_sanitized"
    )
    contents = path.read_text(encoding="utf-8")
    assert (
        "DO NOT STORE" not in contents
        and "private-name.png" not in contents
        and "123456789" not in contents
    )
    assert "arbitrary" not in events[0]
    if os.name != "nt":
        assert os.stat(directory).st_mode & 0o777 == 0o700
        assert os.stat(path).st_mode & 0o777 == 0o600
    assert path.read_bytes().endswith(b"\n")
    assert b"\r" not in path.read_bytes()


def test_simultaneous_log_events_are_valid_json_lines(tmp_path):
    path = configure_logging(tmp_path / "audit")
    with ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(lambda i: log_event("parallel.test", count=i), range(100)))
    events = _events(path)
    assert len(events) == 100 and {event["count"] for event in events} == set(range(100))


def test_windows_logging_ignores_posix_modes_and_does_not_require_fchmod(tmp_path, monkeypatch):
    directory = tmp_path / "existing"
    directory.mkdir(mode=0o755)
    if os.name != "nt":
        os.chmod(directory, 0o755)
    monkeypatch.setattr(observability, "_WINDOWS", True)

    def no_fchmod(*args):
        pytest.fail("Windows logging must not rely on fchmod")

    monkeypatch.setattr(os, "fchmod", no_fchmod, raising=False)
    real_open = os.open
    binary_flag = getattr(os, "O_BINARY", None)
    simulated_flag = binary_flag is None
    if simulated_flag:
        binary_flag = 1 << 28
        monkeypatch.setattr(os, "O_BINARY", binary_flag, raising=False)
    opened_flags = []

    def check_open(path, flags, mode=0o777, *args, **kwargs):
        opened_flags.append(flags)
        if simulated_flag:
            flags &= ~binary_flag
        return real_open(path, flags, mode, *args, **kwargs)

    monkeypatch.setattr(os, "open", check_open)
    path = configure_logging(directory)
    log_event("windows.test", status="passed")
    assert opened_flags and opened_flags[-1] & binary_flag
    assert _events(path)[0]["event"] == "windows.test"
    assert path.read_bytes().endswith(b"\n") and b"\r" not in path.read_bytes()


def test_close_logging_releases_the_file_and_next_event_reopens_default(private_test_logs):
    path = private_test_logs / "document-ocr.jsonl"
    log_event("first")
    first_run = _events(path)[0]["run_id"]
    close_logging()
    close_logging()  # Idempotent.
    log_event("second")
    assert [event["event"] for event in _events(path)] == ["first", "second"]
    assert _events(path)[1]["run_id"] != first_run


def test_rejects_symlink_log_directory_and_file(tmp_path):
    real = tmp_path / "real"
    real.mkdir(mode=0o700)
    alias = tmp_path / "alias"
    try:
        alias.symlink_to(real, target_is_directory=True)
    except (OSError, NotImplementedError):
        if os.name == "nt":
            pytest.skip("Windows symlink creation requires Developer Mode or privileges")
        raise
    with pytest.raises(DocumentError) as error:
        configure_logging(alias)
    assert error.value.code == ErrorCode.LOGGING_FAILURE
    secret = tmp_path / "secret"
    secret.write_text("keep intact", encoding="utf-8")
    (real / "document-ocr.jsonl").symlink_to(secret)
    with pytest.raises(DocumentError):
        configure_logging(real)
    assert secret.read_text(encoding="utf-8") == "keep intact"


def test_rejects_windows_reparse_points_even_when_not_symlinks():
    class Junction:
        def lstat(self):
            return SimpleNamespace(
                st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT
            )

    with pytest.raises(OSError, match="reparse"):
        observability._reject_link_or_reparse_point(Junction())


@pytest.mark.skipif(os.name != "nt", reason="Windows junctions are platform-specific")
def test_rejects_native_windows_junction_log_directory(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    junction = tmp_path / "junction"
    created = subprocess.run(
        ["cmd", "/d", "/c", "mklink", "/J", str(junction), str(real)],
        capture_output=True,
    )
    if created.returncode:
        pytest.skip("Junction creation is unavailable on this filesystem")
    try:
        with pytest.raises(DocumentError) as error:
            configure_logging(junction)
        assert error.value.code == ErrorCode.LOGGING_FAILURE
    finally:
        os.rmdir(junction)


def test_rejects_hardlinked_log_file(tmp_path):
    directory = tmp_path / "audit"
    directory.mkdir(mode=0o700)
    secret = tmp_path / "secret"
    secret.write_text("keep intact", encoding="utf-8")
    try:
        os.link(secret, directory / "document-ocr.jsonl")
    except (OSError, NotImplementedError):
        if os.name == "nt":
            pytest.skip("Hard links are unavailable on this Windows filesystem")
        raise
    with pytest.raises(DocumentError) as error:
        configure_logging(directory)
    assert error.value.code == ErrorCode.LOGGING_FAILURE
    assert secret.read_text(encoding="utf-8") == "keep intact"


@pytest.mark.skipif(os.name == "nt", reason="POSIX mode bits do not describe Windows ACLs")
def test_rejects_existing_non_private_directories_without_changing_them(tmp_path):
    existing = tmp_path / "shared"
    existing.mkdir(mode=0o755)
    os.chmod(existing, 0o755)
    with pytest.raises(DocumentError):
        configure_logging(existing)
    assert os.stat(existing).st_mode & 0o777 == 0o755
    assert not (existing / "document-ocr.jsonl").exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX mode bits do not describe Windows ACLs")
def test_existing_log_file_is_restricted_on_posix(tmp_path):
    directory = tmp_path / "audit"
    directory.mkdir(mode=0o700)
    path = directory / "document-ocr.jsonl"
    path.write_text("old\n", encoding="utf-8")
    os.chmod(path, 0o644)
    assert configure_logging(directory) == path
    assert os.stat(path).st_mode & 0o777 == 0o600


def test_invalid_event_or_level_is_not_written(tmp_path):
    path = configure_logging(tmp_path / "audit")
    with pytest.raises(ValueError):
        log_event("event with arbitrary text")
    with pytest.raises(ValueError):
        log_event("valid", level="invalid")
    assert Path(path).read_text(encoding="utf-8") == ""


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="named pipes are unavailable")
def test_fifo_log_target_is_rejected_without_blocking(tmp_path):
    directory = tmp_path / "audit"
    directory.mkdir(mode=0o700)
    os.mkfifo(directory / "document-ocr.jsonl", mode=0o600)
    with pytest.raises(DocumentError) as error:
        configure_logging(directory)
    assert error.value.code == ErrorCode.LOGGING_FAILURE
