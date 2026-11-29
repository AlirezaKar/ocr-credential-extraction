import os
import sys
import types
from dataclasses import dataclass

import numpy as np
import pytest

from document_ocr.errors import DocumentError, ErrorCode
from document_ocr.ocr.hezar import _MODEL_CACHE, MODEL_FILES, HezarOCREngine


def _model_dir(path):
    path.mkdir()
    for name in MODEL_FILES:
        file = path / name
        file.parent.mkdir(exist_ok=True)
        file.write_bytes(b"a test placeholder, not real weights")
    return path


@pytest.fixture(autouse=True)
def clear_model_cache():
    _MODEL_CACHE.clear()
    yield
    _MODEL_CACHE.clear()


def test_load_is_cached_offline_cpu_weights_only_and_bgr_is_converted(tmp_path, monkeypatch):
    calls = []
    predictions = []

    @dataclass
    class ModelOutput:
        text: str
        score: float

    class FakeModel:
        @staticmethod
        def load(path, **kwargs):
            calls.append((path, kwargs))
            return FakeModel()

        def predict(self, image, **kwargs):
            predictions.append((image.copy(), kwargs))
            return [ModelOutput("متن", 0.83)]

    module = types.ModuleType("hezar.models")
    module.Model = FakeModel
    parent = types.ModuleType("hezar")
    parent.__path__ = []
    monkeypatch.setitem(sys.modules, "hezar", parent)
    monkeypatch.setitem(sys.modules, "hezar.models", module)
    for key in (
        "HF_HUB_OFFLINE",
        "TRANSFORMERS_OFFLINE",
        "TORCH_FORCE_WEIGHTS_ONLY_LOAD",
        "TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD",
    ):
        monkeypatch.setenv(key, "not-set")
    directory = _model_dir(tmp_path / "model")
    first, second = HezarOCREngine(directory), HezarOCREngine(directory)
    image = np.array([[[10, 20, 30], [40, 50, 60]]], dtype=np.uint8)
    result = first.recognize(image, language="fa", profile="persian_text")
    second.recognize(image, language="fa", profile="numeric")
    assert result.text == "متن" and result.confidence == 0.83
    assert len(calls) == 1
    assert calls[0] == (str(directory.resolve()), {"load_locally": True, "device": "cpu"})
    assert predictions[0][1] == {"device": "cpu", "return_scores": True}
    assert predictions[0][0][0, 0].tolist() == [30, 20, 10]
    assert os.environ["HF_HUB_OFFLINE"] == "1"
    assert os.environ["TRANSFORMERS_OFFLINE"] == "1"
    assert os.environ["TORCH_FORCE_WEIGHTS_ONLY_LOAD"] == "1"
    assert "TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD" not in os.environ
    assert (
        not first.confidence_calibrated
        and not first.supports_multiline
        and not first.supports_latin_letters
    )


def test_missing_model_and_unsupported_language_never_load(tmp_path, monkeypatch):
    def unexpected(_):
        raise AssertionError("must not load")

    monkeypatch.setattr("document_ocr.ocr.hezar._load_model", unexpected)
    engine = HezarOCREngine(tmp_path / "missing")
    with pytest.raises(DocumentError) as error:
        engine.recognize(np.zeros((20, 30, 3), np.uint8), language="fa", profile="numeric")
    assert error.value.code == ErrorCode.OCR_FAILURE and "local" in error.value.message.lower()
    with pytest.raises(DocumentError) as error:
        engine.recognize(np.zeros((20, 30, 3), np.uint8), language="en", profile="numeric")
    assert "language" in error.value.message.lower()


@pytest.mark.parametrize("score", [None, float("nan"), float("inf"), -0.1, 1.01, "bad"])
def test_invalid_unavailable_score_is_not_promoted_to_confidence(score):
    class Model:
        def predict(self, image, **kwargs):
            return [{"text": "متن", "score": score}]

    engine = HezarOCREngine(None)
    engine._model = Model()
    result = engine.recognize(np.zeros((20, 30, 3), np.uint8), language="fa", profile="numeric")
    assert result.text == "متن" and result.confidence is None


@pytest.mark.parametrize(
    "outputs", [[], [{"text": None}], [{"text": "x" * 4097}], [{"text": "a"}, {"text": "b"}]]
)
def test_unexpected_model_result_is_a_sanitized_error(outputs):
    class Model:
        def predict(self, image, **kwargs):
            return outputs

    engine = HezarOCREngine(None)
    engine._model = Model()
    with pytest.raises(DocumentError) as error:
        engine.recognize(np.zeros((20, 30, 3), np.uint8), language="fa", profile="persian_text")
    assert error.value.code == ErrorCode.OCR_FAILURE
    assert error.value.message == "OCR failed for this field."


def test_init_exception_is_sanitized_and_cached(tmp_path, monkeypatch):
    directory = _model_dir(tmp_path / "model")
    calls = []

    def fail(path):
        calls.append(path)
        raise DocumentError(
            ErrorCode.OCR_FAILURE,
            "Hezar CRNN v2 could not initialize from the local CPU model. Check the installation and model files.",
        ) from RuntimeError("private model error")

    monkeypatch.setattr("document_ocr.ocr.hezar._load_model", fail)
    engine = HezarOCREngine(directory)
    for _ in range(2):
        with pytest.raises(DocumentError) as error:
            engine.recognize(np.zeros((20, 30, 3), np.uint8), language="fa", profile="numeric")
        assert "private" not in error.value.message
    assert len(calls) == 1
