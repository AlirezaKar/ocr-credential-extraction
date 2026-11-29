import importlib.util
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

from document_ocr.config import Settings
from document_ocr.observability import configure_logging
from document_ocr.ocr.base import OCRResult
from document_ocr.templates.registry import TemplateRegistry


@pytest.fixture(autouse=True)
def private_test_logs(tmp_path, monkeypatch):
    """Do not write tests' logs into a developer's normal log directory."""
    directory = tmp_path / "logs"
    monkeypatch.setenv("DOC_OCR_LOG_DIR", str(directory))
    configure_logging(directory)
    return directory


@pytest.fixture
def synthetic_module():
    path = Path(__file__).parents[1] / "examples/generate_synthetic.py"
    spec = importlib.util.spec_from_file_location("synthetic_generator", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def sample(synthetic_module):
    return synthetic_module.draw_sample()


@pytest.fixture
def photo(sample):
    h, w = sample.shape[:2]
    canvas_h, canvas_w = 1000, 1400
    src = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
    dst = np.float32([[160, 120], [1225, 145], [1165, 835], [190, 865]])
    matrix = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(sample, matrix, (canvas_w, canvas_h))
    mask = cv2.warpPerspective(np.full((h, w), 255, dtype=np.uint8), matrix, (canvas_w, canvas_h))
    canvas = np.full((canvas_h, canvas_w, 3), 75, dtype=np.uint8)
    canvas[mask > 0] = warped[mask > 0]
    return canvas


@pytest.fixture
def registry():
    return TemplateRegistry.load()


@pytest.fixture
def clean_settings():
    return Settings.model_validate(
        {
            "quality": {
                "min_width": 100,
                "min_height": 100,
                "min_blur_variance": 0,
                "min_brightness": 0,
                "max_brightness": 255,
                "min_contrast": 0,
                "max_white_clipped_fraction": 1,
                "max_black_clipped_fraction": 1,
            }
        }
    )


class FakeEngine:
    def __init__(self):
        self.calls = []

    def recognize(self, image, *, language, profile):
        self.calls.append((image.shape, language, profile))
        return {
            "persian_text": OCRResult("  علي  كاظمي  ", 0.98),
            "numeric": OCRResult("۰۰۸۴۵۷۵۹۴۸", 0.97),
            "date": OCRResult("۱۴۰۳/۱۲/۳۰", 0.96),
        }[profile]


@pytest.fixture
def engine():
    return FakeEngine()
