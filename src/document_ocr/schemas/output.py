from typing import Literal

from pydantic import Field

from document_ocr.config import StrictModel

ValidationStatus = Literal["passed", "failed", "not_configured", "not_applicable"]


class ErrorInfo(StrictModel):
    code: str
    message: str


class Source(StrictModel):
    filename: str
    page_number: int = Field(ge=1)


class DocumentInfo(StrictModel):
    type: str
    version: str
    side: str | None = None
    template_id: str


class QualityMetrics(StrictModel):
    width: int
    height: int
    blur_variance: float
    brightness: float
    contrast: float
    white_clipped_fraction: float
    black_clipped_fraction: float


class Attempt(StrictModel):
    number: int
    kind: Literal["primary", "fallback"]
    preprocessing: list[str] = Field(default_factory=list)
    raw_text: str | None = Field(default=None, max_length=4096)
    value: str | None = Field(default=None, max_length=4096)
    ocr_confidence: float | None = Field(default=None, ge=0, le=1)
    validation: ValidationStatus = "not_configured"
    validation_errors: list[str] = Field(default_factory=list)
    transformations: list[str] = Field(default_factory=list)
    error: ErrorInfo | None = None


class FieldResult(StrictModel):
    raw_text: str | None = Field(default=None, max_length=4096)
    value: str | None = Field(default=None, max_length=4096)
    ocr_confidence: float | None = Field(default=None, ge=0, le=1)
    validation: ValidationStatus = "not_configured"
    validation_errors: list[str] = Field(default_factory=list)
    transformations: list[str] = Field(default_factory=list)
    review_required: bool = True
    selected_attempt: int | None = None
    attempts: list[Attempt] = Field(default_factory=list, max_length=3)
    error: ErrorInfo | None = None


class Processing(StrictModel):
    outcome: Literal["completed", "partial_failure", "failed"] = "failed"
    alignment: Literal["passed", "skipped", "failed", "not_attempted"] = "not_attempted"
    alignment_score: float | None = Field(default=None, ge=0, le=1)
    template_selection: Literal["explicit", "automatic"] | None = None
    template_match_score: float | None = Field(default=None, ge=0, le=1)
    quality: QualityMetrics | None = None
    duration_ms: float = Field(default=0, ge=0)
    timings_ms: dict[str, float] = Field(default_factory=dict)
    fallback_attempts: int = Field(default=0, ge=0)
    errors: list[ErrorInfo] = Field(default_factory=list)


class DocumentResult(StrictModel):
    schema_version: Literal["0.2"] = "0.2"
    document_id: str
    source: Source
    document: DocumentInfo | None = None
    status: Literal["accepted", "needs_review", "failed"] = "failed"
    warnings: list[str] = Field(default_factory=list)
    fields: dict[str, FieldResult] = Field(default_factory=dict, max_length=100)
    processing: Processing = Field(default_factory=Processing)


class BatchSummary(StrictModel):
    total: int = 0
    accepted: int = 0
    needs_review: int = 0
    failed: int = 0

    def add(self, result: DocumentResult) -> None:
        self.total += 1
        setattr(self, result.status, getattr(self, result.status) + 1)
