import numpy as np
import pytest

from document_ocr.config import AlignmentSettings, QualitySettings
from document_ocr.errors import DocumentError, ErrorCode
from document_ocr.imaging.alignment import align_detect, align_skip, order_corners
from document_ocr.imaging.quality import assess_quality
from document_ocr.imaging.roi import crop_field, preprocess
from document_ocr.templates.schema import FieldConfig, PreprocessConfig


def test_quality_warns_for_unusable_image():
    metrics, warnings = assess_quality(np.full((40, 50, 3), 255, np.uint8), QualitySettings())
    assert metrics.width == 50
    assert {"low_resolution", "blurry", "bright", "low_contrast", "white_clipping_or_glare"} <= set(
        warnings
    )


def test_crop_margins_are_clipped_and_invalid_roi_fails():
    image = np.zeros((20, 30, 3), np.uint8)
    crop = crop_field(image, FieldConfig(roi=(0, 1, 10, 10), margin=3))
    assert crop.shape == (13, 13, 3)
    with pytest.raises(DocumentError) as error:
        crop_field(image, FieldConfig(roi=(0, 0, 40, 10)))
    assert error.value.code == ErrorCode.ROI_EXTRACTION_FAILURE


def test_preprocessing_only_applies_configured_operations():
    crop = np.full((20, 30, 3), 100, np.uint8)
    config = PreprocessConfig(
        operations=["grayscale", "upscale"], quality_overrides={"low_contrast": ["contrast"]}
    )
    processed, applied = preprocess(crop, config, ["low_contrast"])
    assert processed.shape == (40, 60, 3)
    assert applied == ["grayscale", "upscale", "contrast"]
    raw, applied = preprocess(crop, PreprocessConfig(), [])
    assert applied == []
    assert np.array_equal(raw, crop)


def test_corners_are_consistently_ordered():
    corners = np.float32([[95, 90], [0, 100], [0, 0], [100, 5]])
    assert np.allclose(order_corners(corners), [[0, 0], [100, 5], [95, 90], [0, 100]])
    with pytest.raises(ValueError):
        order_corners(np.float32([[0, 0], [0, 0], [0, 1], [1, 1]]))


def test_photo_alignment_and_no_silent_resize(photo):
    aligned = align_detect(photo, 1000, 630, AlignmentSettings())
    assert aligned.image.shape == (630, 1000, 3)
    assert aligned.score >= 0.6
    with pytest.raises(DocumentError) as error:
        align_detect(np.full((500, 800, 3), 128, np.uint8), 1000, 630, AlignmentSettings())
    assert error.value.code == ErrorCode.DOCUMENT_ALIGNMENT_FAILURE
    with pytest.raises(DocumentError) as error:
        align_skip(np.zeros((1000, 400, 3), np.uint8), 1000, 630, AlignmentSettings())
    assert error.value.code == ErrorCode.TEMPLATE_INCOMPATIBLE


def test_upscale_refuses_unbounded_intermediate():
    # 900 * 3000 * 4^2 exceeds the 40 MP preprocessing cap.
    crop = np.zeros((900, 3000, 3), np.uint8)
    config = PreprocessConfig(operations=["upscale"], upscale_below_height=1000, upscale_factor=4)
    with pytest.raises(ValueError):
        preprocess(crop, config, [])
