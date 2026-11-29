"""Runtime thresholds; defaults are starting points, not measured guarantees."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class QualitySettings(StrictModel):
    min_width: int = Field(default=400, ge=1)
    min_height: int = Field(default=250, ge=1)
    min_blur_variance: float = Field(default=60.0, ge=0)
    min_brightness: float = Field(default=45.0, ge=0, le=255)
    max_brightness: float = Field(default=240.0, ge=0, le=255)
    min_contrast: float = Field(default=25.0, ge=0)
    max_white_clipped_fraction: float = Field(default=0.50, ge=0, le=1)
    max_black_clipped_fraction: float = Field(default=0.50, ge=0, le=1)

    @model_validator(mode="after")
    def check_bounds(self):
        if self.min_brightness >= self.max_brightness:
            raise ValueError("min_brightness must be below max_brightness")
        return self


class AlignmentSettings(StrictModel):
    min_area_fraction: float = Field(default=0.18, gt=0, lt=1)
    max_area_fraction: float = Field(default=0.98, gt=0, le=1)
    aspect_tolerance: float = Field(default=0.35, gt=0, le=2)
    min_score: float = Field(default=0.60, ge=0, le=1)
    strategies: list[Literal["edges", "threshold"]] = Field(
        default_factory=lambda: ["edges", "threshold"], min_length=1
    )

    @model_validator(mode="after")
    def check_bounds(self):
        if self.min_area_fraction >= self.max_area_fraction:
            raise ValueError("min_area_fraction must be below max_area_fraction")
        return self


class ReviewSettings(StrictModel):
    min_ocr_confidence: float = Field(default=0.85, ge=0, le=1)
    min_alignment_score: float = Field(default=0.65, ge=0, le=1)
    min_template_score: float = Field(default=0.75, ge=0, le=1)
    # Enable only after calibrating the model and thresholds on representative data.
    allow_uncalibrated_ocr: bool = False


class FallbackSettings(StrictModel):
    max_retries_per_field: int = Field(default=1, ge=0, le=2)


class Settings(StrictModel):
    quality: QualitySettings = Field(default_factory=QualitySettings)
    alignment: AlignmentSettings = Field(default_factory=AlignmentSettings)
    review: ReviewSettings = Field(default_factory=ReviewSettings)
    fallback: FallbackSettings = Field(default_factory=FallbackSettings)
    pdf_dpi: int = Field(default=200, ge=72, le=400)
    max_image_pixels: int = Field(default=40_000_000, ge=100, le=200_000_000)
