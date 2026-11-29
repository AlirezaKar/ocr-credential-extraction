"""Local, CPU-only Hezar CRNN v2 field recognition adapter."""

import math
import os
import threading
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from document_ocr.errors import DocumentError, ErrorCode
from document_ocr.observability import log_event
from document_ocr.ocr.base import OCRResult

MODEL_ID = "hezarai/crnn-base-fa-v2"
MODEL_FILES = ("model.pt", "model_config.yaml", "preprocessor/image_processor_config.yaml")
MODEL_DIR_ERROR = (
    "A local Hezar CRNN v2 model directory with the required files is needed. See README."
)
MODEL_INIT_ERROR = "Hezar CRNN v2 could not initialize from the local CPU model. Check the installation and model files."
_MODEL_CACHE: dict[str, Any] = {}
_MODEL_LOCK = threading.Lock()


def _validate_model_dir(path: str | Path | None) -> Path:
    if not path:
        raise DocumentError(ErrorCode.OCR_FAILURE, MODEL_DIR_ERROR)
    directory = Path(path).expanduser().resolve()
    if not directory.is_dir() or any(not (directory / name).is_file() for name in MODEL_FILES):
        raise DocumentError(ErrorCode.OCR_FAILURE, MODEL_DIR_ERROR)
    return directory


def _load_model(directory: Path) -> Any:
    key = str(directory)
    with _MODEL_LOCK:
        if key not in _MODEL_CACHE:
            # Local paths and offline flags prevent model fetches during extraction.
            os.environ["HF_HUB_OFFLINE"] = "1"
            os.environ["TRANSFORMERS_OFFLINE"] = "1"
            # PyTorch model files must be trusted. Enforce weights-only loading.
            os.environ["TORCH_FORCE_WEIGHTS_ONLY_LOAD"] = "1"
            os.environ.pop("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", None)
            try:
                from hezar.models import Model

                _MODEL_CACHE[key] = Model.load(str(directory), load_locally=True, device="cpu")
            except Exception as exc:
                raise DocumentError(ErrorCode.OCR_FAILURE, MODEL_INIT_ERROR) from exc
        return _MODEL_CACHE[key]


def _item_value(item: Any, key: str) -> Any:
    return item.get(key) if isinstance(item, Mapping) else getattr(item, key, None)


class HezarOCREngine:
    """Recognize one upright, single-line ROI; this model is not a detector.

    Its returned score is an uncalibrated mean CTC timestep score, not a
    probability that the field is correct. The model has no Latin alphabet.
    """

    confidence_calibrated = False
    supports_latin_letters = False
    supports_multiline = False

    def __init__(self, model_dir: str | Path | None):
        self.model_dir = model_dir
        self._model: Any = None
        self._initialization_error: DocumentError | None = None

    def _get_model(self) -> Any:
        if self._initialization_error is not None:
            raise self._initialization_error
        if self._model is None:
            started = time.perf_counter()
            log_event("model.loading", stage="processing", engine="hezar_crnn_v2")
            try:
                self._model = _load_model(_validate_model_dir(self.model_dir))
            except DocumentError as exc:
                if exc.code == ErrorCode.LOGGING_FAILURE:
                    raise
                self._initialization_error = exc
                raise
            log_event(
                "model.ready",
                stage="processing",
                engine="hezar_crnn_v2",
                duration_ms=(time.perf_counter() - started) * 1000,
            )
        return self._model

    def recognize(self, image: np.ndarray, *, language: str, profile: str) -> OCRResult:
        if language != "fa":
            raise DocumentError(
                ErrorCode.OCR_FAILURE,
                "The configured OCR language is not supported by this engine.",
            )
        try:
            if (
                not isinstance(image, np.ndarray)
                or image.ndim != 3
                or image.shape[2] != 3
                or not image.size
            ):
                raise ValueError("invalid image")
            # OpenCV hands us BGR; Hezar's image processor interprets arrays as RGB.
            rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
            results = self._get_model().predict(rgb, device="cpu", return_scores=True)
            if not isinstance(results, (list, tuple)) or len(results) != 1:
                raise ValueError("unexpected OCR output")
            text = _item_value(results[0], "text")
            if not isinstance(text, str) or len(text) > 4096:
                raise ValueError("invalid OCR text")
            score = _item_value(results[0], "score")
            try:
                score = float(score)
                if not math.isfinite(score) or not 0 <= score <= 1:
                    score = None
            except (TypeError, ValueError):
                score = None
            return OCRResult(text, score)
        except DocumentError:
            raise
        except Exception as exc:
            # Do not expose library exception text; it may include OCR content.
            raise DocumentError(ErrorCode.OCR_FAILURE, "OCR failed for this field.") from exc
