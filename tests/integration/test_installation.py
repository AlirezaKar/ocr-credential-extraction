"""Regression coverage for the one-command installation and example entry points."""

import importlib.metadata
import json
import os
import subprocess
import sys
import sysconfig
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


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
    scripts = Path(sysconfig.get_path("scripts"))
    executable = scripts / ("document-ocr.exe" if os.name == "nt" else "document-ocr")
    assert executable.is_file(), (
        "Install the project with python -m pip install -r requirements.txt"
    )
    completed = subprocess.run(
        [str(executable), "test", "evaluate", "--log-dir", str(tmp_path / "cli-logs")],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(completed.stdout)["status"] == "passed"


def test_persian_crop_generator_has_its_dependencies(tmp_path):
    font = Path(
        os.environ.get("DOC_OCR_TEST_FONT", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    )
    if not font.is_file():
        pytest.skip("Set DOC_OCR_TEST_FONT to a font with Persian glyphs")
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "examples" / "generate_persian_crops.py"),
            "--font",
            str(font),
            "--output",
            str(tmp_path / "crops"),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    assert (tmp_path / "crops" / "persian_text.png").is_file()
    assert (tmp_path / "crops" / "persian_digits.png").is_file()
