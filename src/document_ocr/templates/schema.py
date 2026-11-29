"""Validated, versioned external template configuration."""

import re
from pathlib import PurePosixPath
from typing import Literal

from pydantic import Field, field_validator, model_validator

from document_ocr.config import StrictModel

Slug = str
Operation = Literal["grayscale", "contrast", "denoise", "adaptive_threshold", "upscale"]
Roi = tuple[int, int, int, int]


def _check_slug(value: str) -> str:
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", value):
        raise ValueError("identifiers must be lowercase ASCII letters, digits or underscores")
    return value


def _check_roi(roi: Roi, width: int, height: int) -> None:
    x1, y1, x2, y2 = roi
    if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
        raise ValueError("ROI must be non-empty and within reference dimensions")


class NormalizationConfig(StrictModel):
    persian_characters: bool = True
    digits: Literal["ascii", "persian", "preserve"] = "ascii"
    whitespace: bool = True


class PreprocessConfig(StrictModel):
    operations: list[Operation] = Field(default_factory=list)
    # Add these operations only when the corresponding quality warning is present.
    quality_overrides: dict[str, list[Operation]] = Field(default_factory=dict)
    upscale_factor: float = Field(default=2.0, gt=1, le=4)
    upscale_below_height: int = Field(default=48, ge=1, le=1000)

    @model_validator(mode="after")
    def validate_operations(self):
        quality_codes = {
            "low_resolution",
            "low_effective_resolution",
            "blurry",
            "dark",
            "bright",
            "low_contrast",
            "white_clipping_or_glare",
            "black_clipping_or_shadow",
        }
        if set(self.quality_overrides) - quality_codes:
            raise ValueError("unknown quality warning in preprocessing override")
        for operations in [self.operations, *self.quality_overrides.values()]:
            if len(operations) > 5 or len(set(operations)) != len(operations):
                raise ValueError("preprocessing operations must be unique and bounded")
        return self


class DateRule(StrictModel):
    format: Literal["YYYY/MM/DD", "YYYY-MM-DD", "YYYYMMDD"] = "YYYY/MM/DD"
    calendar: Literal["jalali", "gregorian"] = "jalali"


class ValidationRules(StrictModel):
    required: bool = False
    length: int | None = Field(default=None, ge=1, le=4096)
    min_length: int | None = Field(default=None, ge=0, le=4096)
    max_length: int | None = Field(default=None, ge=1, le=4096)
    allowed_pattern: str | None = Field(default=None, min_length=1, max_length=500)
    numeric_only: bool = False
    date: DateRule | None = None
    national_id_checksum: bool = False

    @field_validator("allowed_pattern")
    @classmethod
    def valid_pattern(cls, value):
        if value is not None:
            import regex

            try:
                regex.compile(value)
            except regex.error as exc:
                raise ValueError("invalid allowed_pattern") from exc
        return value

    @model_validator(mode="after")
    def check_lengths(self):
        if (
            self.min_length is not None
            and self.max_length is not None
            and self.min_length > self.max_length
        ):
            raise ValueError("min_length cannot exceed max_length")
        if self.length is not None and (
            (self.min_length is not None and self.length < self.min_length)
            or (self.max_length is not None and self.length > self.max_length)
        ):
            raise ValueError("length conflicts with min_length/max_length")
        return self

    def configured(self) -> bool:
        return bool(
            self.required
            or self.length is not None
            or self.min_length is not None
            or self.max_length is not None
            or self.allowed_pattern is not None
            or self.numeric_only
            or self.date
            or self.national_id_checksum
        )


class FieldConfig(StrictModel):
    roi: Roi
    margin: int = Field(default=0, ge=0, le=200)
    profile: Literal["persian_text", "numeric", "alphanumeric", "date"] = "persian_text"
    # CRNN recognizes a single text line; never assume an unannotated ROI is one.
    text_layout: Literal["single_line", "multiline", "unknown"] = "unknown"
    ocr_language: Literal["fa"] | None = None
    normalization: NormalizationConfig = Field(default_factory=NormalizationConfig)
    preprocessing: PreprocessConfig = Field(default_factory=PreprocessConfig)
    retry_preprocessing: list[PreprocessConfig] = Field(default_factory=list, max_length=2)
    validation: ValidationRules = Field(default_factory=ValidationRules)
    min_ocr_confidence: float | None = Field(default=None, ge=0, le=1)


class Anchor(StrictModel):
    roi: Roi
    min_correlation: float = Field(default=0.70, ge=0, le=1)


class MatchingConfig(StrictModel):
    reference_image: str | None = None
    anchors: list[Anchor] = Field(default_factory=list, max_length=20)
    min_score: float = Field(default=0.75, ge=0, le=1)
    min_visual_score: float = Field(default=0.55, ge=0, le=1)
    ambiguity_margin: float = Field(default=0.08, ge=0, le=1)
    min_feature_matches: int = Field(default=8, ge=4, le=500)
    min_inliers: int = Field(default=6, ge=4, le=500)

    @field_validator("reference_image")
    @classmethod
    def relative_asset_path(cls, value):
        if value is not None:
            p = PurePosixPath(value)
            if p.is_absolute() or ".." in p.parts or not p.parts or "\\" in value:
                raise ValueError(
                    "reference_image must be a relative path within the template directory"
                )
        return value

    @model_validator(mode="after")
    def validate_matching(self):
        if self.anchors and not self.reference_image:
            raise ValueError("anchors require reference_image")
        if self.min_inliers > self.min_feature_matches:
            raise ValueError("min_inliers cannot exceed min_feature_matches")
        return self


class TemplateConfig(StrictModel):
    template_id: Slug
    document_type: Slug
    version: str = Field(min_length=1, max_length=80)
    side: Literal["front", "back"] | None = None
    description: str = Field(default="", max_length=1000)
    production_ready: bool = False
    reference_width: int = Field(ge=16, le=20000)
    reference_height: int = Field(ge=16, le=20000)
    allowed_inputs: list[Literal["image", "pdf"]] = Field(
        default_factory=lambda: ["image", "pdf"], min_length=1
    )
    ocr_language: Literal["fa"] = "fa"
    fields: dict[str, FieldConfig] = Field(min_length=1, max_length=100)
    matching: MatchingConfig = Field(default_factory=MatchingConfig)

    @field_validator("template_id", "document_type")
    @classmethod
    def slug(cls, value):
        return _check_slug(value)

    @model_validator(mode="after")
    def validate_rois(self):
        if self.reference_width * self.reference_height > 40_000_000:
            raise ValueError("reference image exceeds the template pixel limit")
        for name, config in self.fields.items():
            _check_slug(name)
            _check_roi(config.roi, self.reference_width, self.reference_height)
        for anchor in self.matching.anchors:
            _check_roi(anchor.roi, self.reference_width, self.reference_height)
        return self
