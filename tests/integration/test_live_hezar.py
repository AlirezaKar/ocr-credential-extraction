"""Optional offline CPU smoke tests, using only fictional generated content."""

import importlib.util
import os
import socket
from pathlib import Path

import cv2
import numpy as np
import pytest

from document_ocr.ocr.hezar import _MODEL_CACHE, HezarOCREngine
from document_ocr.pipeline import DocumentPipeline

pytestmark = pytest.mark.skipif(
    not os.environ.get("DOC_OCR_HEZAR_MODEL_DIR"), reason="local Hezar model directory not supplied"
)


def test_real_hezar_cpu_on_fictional_card_without_network(
    tmp_path, sample, registry, monkeypatch, private_test_logs
):
    connections = []

    def block_network(sock, address):
        connections.append(address)
        raise OSError("Network disabled for local inference test")

    _MODEL_CACHE.clear()
    monkeypatch.setattr(socket.socket, "connect", block_network)
    path = tmp_path / "synthetic.png"
    assert cv2.imwrite(str(path), sample)
    engine = HezarOCREngine(os.environ["DOC_OCR_HEZAR_MODEL_DIR"])
    result = next(
        DocumentPipeline(
            registry, engine, template_id="synthetic_card_front", alignment="skip"
        ).process([path])
    )
    assert result.processing.outcome == "completed"
    assert result.status == "needs_review"
    assert "ocr_score_uncalibrated" in result.warnings
    assert result.fields["name"].value == "متن آزمایشی"
    assert result.fields["national_id"].value == "0084575948"
    assert result.fields["birth_date"].value == "1403/12/30"
    assert all(field.validation == "passed" for field in result.fields.values())
    assert connections == []
    logs = (private_test_logs / "document-ocr.jsonl").read_text()
    assert "model.ready" in logs
    assert "synthetic.png" not in logs and "متن آزمایشی" not in logs and "0084575948" not in logs


def test_real_hezar_cpu_on_fictional_persian_crops(monkeypatch):
    connections = []

    def block_network(sock, address):
        connections.append(address)
        raise OSError("Network disabled for local inference test")

    _MODEL_CACHE.clear()
    monkeypatch.setattr(socket.socket, "connect", block_network)
    path = Path(__file__).parents[2] / "examples/generate_persian_crops.py"
    spec = importlib.util.spec_from_file_location("persian_fixtures", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    font = Path(os.environ.get("DOC_OCR_TEST_FONT", str(module.DEFAULT_FONT)))
    if not font.is_file():
        pytest.skip("Persian-capable test font is not installed")
    engine = HezarOCREngine(os.environ["DOC_OCR_HEZAR_MODEL_DIR"])
    text_crop = cv2.cvtColor(
        np.asarray(module.draw_crop(module.PERSIAN_TEXT, font)), cv2.COLOR_RGB2BGR
    )
    result = engine.recognize(text_crop, language="fa", profile="persian_text")
    assert result.text == module.PERSIAN_TEXT
    numeric_crop = cv2.cvtColor(
        np.asarray(module.draw_crop(module.PERSIAN_DIGITS, font)), cv2.COLOR_RGB2BGR
    )
    numeric = engine.recognize(numeric_crop, language="fa", profile="numeric")
    assert any(char.isdecimal() for char in numeric.text)
    assert connections == []
