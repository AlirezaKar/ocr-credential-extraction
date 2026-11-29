"""Regression coverage for the one-command installation and example entry points."""

import importlib.metadata
import json
import os
import subprocess
import sys
import sysconfig
from pathlib import Path

import pytest
from PIL import Image

from examples._fonts import DEFAULT_FONT

ROOT = Path(__file__).resolve().parents[2]


def _executable():
    scripts = Path(sysconfig.get_path("scripts"))
    executable = scripts / ("document-ocr.exe" if os.name == "nt" else "document-ocr")
    assert executable.is_file(), (
        "Install the project with python -m pip install -r requirements.txt"
    )
    return executable


def test_requirements_installs_project_with_ocr_and_example_extras():
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    assert "-e .[ocr,test]" in [line.strip() for line in lines if line.strip()]
    dist = importlib.metadata.distribution("iranian-document-ocr")
    assert any(
        entry.name == "document-ocr" and entry.value == "document_ocr.cli:main"
        for entry in dist.entry_points
    )
    requirements = "\n".join(dist.requires or []).lower()
    assert all(
        package in requirements
        for package in ("hezar", "torch", "huggingface-hub", "arabic-reshaper", "python-bidi")
    )


def test_installed_cli_runs_from_outside_the_project(tmp_path):
    completed = subprocess.run(
        [str(_executable()), "test", "evaluate", "--log-dir", str(tmp_path / "cli-logs")],
        cwd=tmp_path,
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    assert json.loads(completed.stdout)["status"] == "passed"


def test_default_crop_and_processing_commands_reach_ocr(tmp_path):
    # Use the user's default commands and no system-font or log-dir overrides.
    env = os.environ.copy()
    env.pop("DOC_OCR_TEST_FONT", None)
    env.pop("DOC_OCR_LOG_DIR", None)
    subprocess.run(
        [sys.executable, str(ROOT / "examples" / "generate_persian_crops.py")],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    crops = tmp_path / "outputs" / "persian_crops"
    for name in ("persian_text.png", "persian_digits.png"):
        with Image.open(crops / name) as image:
            assert image.size == (800, 130)
            assert image.convert("L").getextrema()[0] < 255

    # No model is needed to prove initialization proceeded past logging.
    completed = subprocess.run(
        [
            str(_executable()),
            "test",
            "process",
            "outputs/persian_crops/persian_text.png",
            "--model-dir",
            "missing-model",
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        encoding="utf-8",
    )
    assert completed.returncode == 1
    result = json.loads(completed.stdout)
    assert result["stage"] == "processing"
    assert result["result"]["error"]["code"] == "ocr_failure"
    raw = (tmp_path / "logs" / "document-ocr.jsonl").read_bytes()
    assert raw.endswith(b"\n") and b"\r" not in raw
    assert any(
        json.loads(line)["event"] == "diagnostic.processing_started" for line in raw.splitlines()
    )


@pytest.mark.parametrize("generator", ["crops", "card"])
def test_generators_honor_explicit_font_and_environment_overrides(tmp_path, generator):
    if generator == "crops":
        script = ROOT / "examples" / "generate_persian_crops.py"
        output = ["--output", str(tmp_path / "crops")]
        target = tmp_path / "crops" / "persian_text.png"
    else:
        script = ROOT / "examples" / "generate_synthetic.py"
        target = tmp_path / "card.png"
        output = [str(target)]
    env = os.environ.copy()
    env["DOC_OCR_TEST_FONT"] = str(tmp_path / "missing-env.ttf")
    command = [sys.executable, str(script), *output]

    invalid_env = subprocess.run(command, env=env, capture_output=True, encoding="utf-8")
    assert invalid_env.returncode != 0
    assert "DOC_OCR_TEST_FONT" in invalid_env.stderr and "Traceback" not in invalid_env.stderr
    assert not target.exists()

    # --font wins even when the environment points to an invalid file.
    subprocess.run(
        [*command, "--font", str(DEFAULT_FONT)],
        env=env,
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    assert target.is_file()

    # The environment override also works by itself.
    env["DOC_OCR_TEST_FONT"] = str(DEFAULT_FONT)
    subprocess.run(command, env=env, capture_output=True, encoding="utf-8", check=True)

    # An invalid explicit choice must not silently fall back to a valid environment font.
    invalid_arg = subprocess.run(
        [*command, "--font", str(tmp_path / "missing-argument.ttf")],
        env=env,
        capture_output=True,
        encoding="utf-8",
    )
    assert invalid_arg.returncode != 0
    assert "--font" in invalid_arg.stderr and "Traceback" not in invalid_arg.stderr


@pytest.mark.parametrize("generator", ["crops", "card"])
def test_generators_write_to_unicode_paths(tmp_path, generator):
    directory = tmp_path / "پوشه آزمایشی"
    if generator == "crops":
        script = ROOT / "examples" / "generate_persian_crops.py"
        arguments = ["--output", str(directory)]
        target = directory / "persian_text.png"
    else:
        script = ROOT / "examples" / "generate_synthetic.py"
        target = directory / "نمونه.png"
        arguments = [str(target)]
    env = os.environ.copy()
    env.pop("DOC_OCR_TEST_FONT", None)
    # Exercise the Windows stdout policy when the output path contains Persian.
    env["PYTHONIOENCODING"] = "cp1252" if os.name == "nt" else "utf-8"
    subprocess.run(
        [sys.executable, str(script), *arguments],
        env=env,
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    with Image.open(target) as image:
        assert image.convert("L").getextrema()[0] < 255
