import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import cv2
import pytest

from examples import generate_persian_crops

ROOT = Path(__file__).resolve().parents[2]


def _environment():
    env = os.environ.copy()
    env.pop("DOC_OCR_LOG_DIR", None)
    env["PYTHONIOENCODING"] = "cp1252" if os.name == "nt" else "utf-8"
    return env


def _run_menu(root, inputs, env=None):
    return subprocess.run(
        [sys.executable, "-m", "document_ocr.menu"],
        cwd=root,
        env=env or _environment(),
        input=inputs,
        capture_output=True,
        encoding="utf-8",
        timeout=60,
        check=True,
    )


def _json_payloads(output):
    payloads = []
    for line in output.splitlines():
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            payloads.append(value)
    return payloads


def test_menu_creates_uploads_and_runs_independent_evaluation(tmp_path):
    completed = _run_menu(tmp_path, "5\n\n0\n")
    assert (tmp_path / "uploads").is_dir()
    assert any(
        payload.get("stage") == "evaluation" and payload.get("status") == "passed"
        for payload in _json_payloads(completed.stdout)
    )
    assert "Command completed" in completed.stdout and "Exiting." in completed.stdout
    assert (tmp_path / "logs" / "document-ocr.jsonl").is_file()


def test_menu_selects_multiple_uploads_and_runs_preprocessing(tmp_path, sample):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    ok, encoded = cv2.imencode(".png", sample)
    assert ok
    names = ("fictional & 100%! .png", "another image.PNG")
    for name in names:
        (uploads / name).write_bytes(encoded.tobytes())
    (uploads / "not-an-input.txt").write_text("ignore", encoding="utf-8")

    # Select all, enable skip alignment for this already-aligned fictional card,
    # run preprocessing, and return to the menu.
    completed = _run_menu(tmp_path, "1\nall\n7\n4\n0\n2\n\n0\n")
    results = [
        item for item in _json_payloads(completed.stdout) if item.get("stage") == "preprocessing"
    ]
    assert len(results) == 1
    assert results[0]["summary"] == {"total": 2, "passed": 2, "failed": 0}
    assert "Selected 2 file(s)." in completed.stdout
    assert "not-an-input.txt" not in completed.stdout
    logs = (tmp_path / "logs" / "document-ocr.jsonl").read_text(encoding="utf-8")
    assert all(name not in logs for name in names)


@pytest.mark.skipif(os.name != "nt", reason="The batch launcher requires Windows cmd.exe")
def test_batch_launcher_uses_its_own_folder_and_supports_unicode_files(tmp_path):
    application = tmp_path / "app & test"
    application.mkdir()
    batch = application / "test_app.bat"
    shutil.copy2(ROOT / "test_app.bat", batch)
    uploads = application / "uploads"
    uploads.mkdir()
    filename = "نمونه & 100%! .png"
    (uploads / filename).write_bytes(b"fixture")
    elsewhere = tmp_path / "another working directory"
    elsewhere.mkdir()
    env = _environment()
    env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")

    completed = subprocess.run(
        [str(batch)],
        shell=True,
        cwd=elsewhere,
        env=env,
        input="1\n1\n5\n\n0\n",
        capture_output=True,
        encoding="utf-8",
        timeout=60,
        check=True,
    )
    assert filename in completed.stdout and "Selected 1 file(s)." in completed.stdout
    assert any(payload.get("status") == "passed" for payload in _json_payloads(completed.stdout))
    assert (application / "logs" / "document-ocr.jsonl").is_file()
    assert not (elsewhere / "uploads").exists()


@pytest.mark.skipif(
    not os.environ.get("DOC_OCR_HEZAR_MODEL_DIR"), reason="local Hezar model directory not supplied"
)
def test_menu_processes_a_fictional_crop_with_local_hezar(tmp_path):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    generate_persian_crops.draw_crop(generate_persian_crops.PERSIAN_TEXT).save(uploads / "crop.png")
    completed = _run_menu(tmp_path, "1\n1\n3\n\n0\n")
    results = [
        item for item in _json_payloads(completed.stdout) if item.get("stage") == "processing"
    ]
    assert len(results) == 1 and results[0]["status"] == "passed"
    assert results[0]["result"]["raw_text"]
