import cv2
import numpy as np

from document_ocr.config import QualitySettings
from document_ocr.schemas.output import QualityMetrics


def assess_quality(
    image: np.ndarray, settings: QualitySettings
) -> tuple[QualityMetrics, list[str]]:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    height, width = gray.shape
    metrics = QualityMetrics(
        width=width,
        height=height,
        blur_variance=round(float(cv2.Laplacian(gray, cv2.CV_64F).var()), 3),
        brightness=round(float(gray.mean()), 3),
        contrast=round(float(gray.std()), 3),
        white_clipped_fraction=round(float(np.mean(gray >= 250)), 4),
        black_clipped_fraction=round(float(np.mean(gray <= 5)), 4),
    )
    warnings = []
    if width < settings.min_width or height < settings.min_height:
        warnings.append("low_resolution")
    if metrics.blur_variance < settings.min_blur_variance:
        warnings.append("blurry")
    if metrics.brightness < settings.min_brightness:
        warnings.append("dark")
    if metrics.brightness > settings.max_brightness:
        warnings.append("bright")
    if metrics.contrast < settings.min_contrast:
        warnings.append("low_contrast")
    if metrics.white_clipped_fraction > settings.max_white_clipped_fraction:
        warnings.append("white_clipping_or_glare")
    if metrics.black_clipped_fraction > settings.max_black_clipped_fraction:
        warnings.append("black_clipping_or_shadow")
    return metrics, warnings
