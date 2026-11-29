import cv2
import numpy as np

from document_ocr.errors import DocumentError, ErrorCode
from document_ocr.templates.schema import FieldConfig, PreprocessConfig


def crop_field(image: np.ndarray, field: FieldConfig) -> np.ndarray:
    height, width = image.shape[:2]
    x1, y1, x2, y2 = field.roi
    if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
        raise DocumentError(
            ErrorCode.ROI_EXTRACTION_FAILURE,
            "Field ROI is invalid or outside the aligned document.",
        )
    margin = field.margin
    result = image[
        max(0, y1 - margin) : min(height, y2 + margin),
        max(0, x1 - margin) : min(width, x2 + margin),
    ]
    if result.size == 0:
        raise DocumentError(ErrorCode.ROI_EXTRACTION_FAILURE, "Field ROI is empty.")
    return result.copy()


def preprocess(
    image: np.ndarray, config: PreprocessConfig, quality_warnings: list[str]
) -> tuple[np.ndarray, list[str]]:
    operations = list(config.operations)
    for warning in quality_warnings:
        for operation in config.quality_overrides.get(warning, []):
            if operation not in operations:
                operations.append(operation)
    result = image.copy()
    applied = []
    for operation in operations:
        if operation == "grayscale":
            if result.ndim == 3:
                result = cv2.cvtColor(result, cv2.COLOR_BGR2GRAY)
            applied.append(operation)
        elif operation == "contrast":
            # CLAHE is only used when explicitly configured.
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            if result.ndim == 3:
                lab = cv2.cvtColor(result, cv2.COLOR_BGR2LAB)
                luminance, a, b = cv2.split(lab)
                result = cv2.cvtColor(cv2.merge([clahe.apply(luminance), a, b]), cv2.COLOR_LAB2BGR)
            else:
                result = clahe.apply(result)
            applied.append(operation)
        elif operation == "denoise":
            result = cv2.GaussianBlur(result, (3, 3), 0)
            applied.append(operation)
        elif operation == "adaptive_threshold":
            if result.ndim == 3:
                result = cv2.cvtColor(result, cv2.COLOR_BGR2GRAY)
            result = cv2.adaptiveThreshold(
                result, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2
            )
            applied.append(operation)
        elif operation == "upscale" and result.shape[0] < config.upscale_below_height:
            scaled_width = round(result.shape[1] * config.upscale_factor)
            scaled_height = round(result.shape[0] * config.upscale_factor)
            if scaled_width * scaled_height > 40_000_000:
                raise ValueError("preprocessed crop exceeds the pixel limit")
            result = cv2.resize(
                result, (scaled_width, scaled_height), interpolation=cv2.INTER_CUBIC
            )
            applied.append(operation)
    # The OCR adapter accepts OpenCV BGR, including after grayscale/threshold.
    if result.ndim == 2:
        result = cv2.cvtColor(result, cv2.COLOR_GRAY2BGR)
    return result, applied
