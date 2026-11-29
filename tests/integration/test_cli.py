import json
import os
import subprocess
import sys

import cv2
from PIL import Image

from document_ocr import cli


def test_cli_jsonl_stream_and_summary(tmp_path, sample, engine, monkeypatch, capsys):
    path = tmp_path / "example.png"
    assert cv2.imwrite(str(path), sample)
    monkeypatch.setattr(cli, "HezarOCREngine", lambda *args: engine)
    status = cli.main(["extract", str(path), "--auto", "--alignment", "skip", "--format", "jsonl"])
    assert status == 2
    captured = capsys.readouterr()
    lines = [json.loads(line) for line in captured.out.splitlines()]
    assert [line["kind"] for line in lines] == ["result", "summary"]
    assert lines[0]["result"]["document"]["template_id"] == "synthetic_card_front"
    assert lines[1]["summary"] == {"total": 1, "accepted": 0, "needs_review": 1, "failed": 0}
    assert captured.err == ""


def test_cli_output_is_private_and_never_overwrites(tmp_path, sample, engine, monkeypatch, capsys):
    path = tmp_path / "example.png"
    assert cv2.imwrite(str(path), sample)
    output = tmp_path / "private" / "result.json"
    monkeypatch.setattr(cli, "HezarOCREngine", lambda *args: engine)
    args = [
        "extract",
        str(path),
        "--template",
        "synthetic_card_front",
        "--alignment",
        "skip",
        "--output",
        str(output),
    ]
    assert cli.main(args) == 2
    if os.name != "nt":
        assert os.stat(output).st_mode & 0o777 == 0o600
    assert json.loads(output.read_text(encoding="utf-8"))["summary"]["total"] == 1
    original = output.read_bytes()
    assert cli.main(args) == 3
    assert output.read_bytes() == original
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "output_serialization_failure"


def test_global_configuration_failure_is_structured(tmp_path, capsys):
    assert cli.main(["list-templates", "--templates", str(tmp_path / "missing")]) == 1
    error = json.loads(capsys.readouterr().out)
    assert error["error"]["code"] == "invalid_template_configuration"


def test_windows_cli_uses_utf8_for_persian_even_with_legacy_redirect(tmp_path):
    crop = tmp_path / "crop.png"
    Image.new("RGB", (100, 50), "white").save(crop)
    env = os.environ.copy()
    env.pop("DOC_OCR_LOG_DIR", None)
    env["PYTHONIOENCODING"] = "cp1252"
    script = """
from document_ocr import cli
from document_ocr.ocr.base import OCRResult

class FakeEngine:
    def recognize(self, image, *, language, profile):
        return OCRResult("متن آزمایشی", 0.99)

cli.HezarOCREngine = lambda *_: FakeEngine()
cli._WINDOWS = True  # Exercise the Windows stdout policy on every CI host.
raise SystemExit(cli.main())
"""
    completed = subprocess.run(
        [sys.executable, "-c", script, "test", "process", str(crop)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
    )
    assert completed.returncode == 0, completed.stderr.decode("cp1252", errors="replace")
    result = json.loads(completed.stdout.decode("utf-8"))
    assert result["status"] == "passed"
    assert result["result"]["raw_text"] == "متن آزمایشی"
