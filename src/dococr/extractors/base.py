"""Extractor contract (spec §11.1). One module per (type x design x face)."""
from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import numpy as np
from ..ocr.engine import OcrNode
from ..config import output_policy
from ..normalize.script import (canonicalize_value, ascii_companion,
                                is_ascii_preserved, value_contains_digits)


@dataclass
class Field:
    value: str | bool | dict | None
    raw: str | None = None
    confidence: float | None = None
    source: dict | None = None
    normalized: bool = True
    validation: str = "not_applicable"
    warning: str | None = None
    alternatives: list | None = None

    def to_dict(self, key: str | None = None) -> dict:
        """Canonical output form (config/output.yaml).

        `value`   -> Persian letters + Persian digits (the owner's rule, applied app-wide)
        `value_ascii` -> same value with ASCII digits, when the value carries digits
        `raw`     -> untouched OCR transcription (provenance; never transliterated)
        Technical keys (ISO dates, MRZ, hashes, ids) are preserved as-is.
        """
        preserve = is_ascii_preserved(key) if key else False
        value = canonicalize_value(self.value, preserve=preserve)
        d = {"value": value, "raw": self.raw,
             "confidence": None if self.confidence is None else round(float(self.confidence), 3),
             "source": self.source, "normalized": self.normalized,
             "validation": self.validation}
        if not preserve and output_policy().get("include_ascii_companion", True) \
                and value_contains_digits(value):
            d["value_ascii"] = ascii_companion(value)
        if self.warning:
            d["warning"] = self.warning
        if self.alternatives:
            d["alternatives"] = self.alternatives
        return d


@dataclass
class ExtractionContext:
    img: np.ndarray                     # canonical frame (enhanced RGB)
    img_bin: np.ndarray                 # binarised twin
    nodes: list[OcrNode]                # OCR on the canonical frame
    doc_type: str
    design: str
    face: str
    field_map: dict
    visual: dict
    read_roi: object                    # callable(roi, pad=0.0, scale=1.0) -> (nodes, bbox)
    debug_dir: str | None = None
    warnings: list = field(default_factory=list)

    def __post_init__(self):
        # every node must carry ROI-relative geometry; do not rely on callers doing it
        w, h = self.card_size
        for n in self.nodes:
            if n.rel == (0.0, 0.0, 0.0, 0.0):
                n.with_rel(w, h)

    @property
    def card_size(self) -> tuple[int, int]:
        return self.img.shape[1], self.img.shape[0]

    def warn(self, code: str, detail: str | None = None):
        entry = {"code": code}
        if detail:
            entry["detail"] = detail
        if entry not in self.warnings:
            self.warnings.append(entry)


@dataclass
class ExtractionResult:
    fields: dict
    warnings: list = field(default_factory=list)
    debug: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {k: (v.to_dict(k) if isinstance(v, Field) else v) for k, v in self.fields.items()}


class Extractor(ABC):
    document_type: str = ""
    design: str = ""
    face: str = ""
    schema_key: str = ""

    @abstractmethod
    def extract(self, ctx: ExtractionContext) -> ExtractionResult: ...

    def probe_labels(self) -> list[str]:
        return []

    # ---- shared helpers -------------------------------------------------
    @staticmethod
    def field(value, node: OcrNode | None = None, *, raw: str | None = None,
              confidence: float | None = None, validation: str = "not_applicable",
              warning: str | None = None, source_extra: dict | None = None,
              normalized: bool = True) -> Field:
        src = node.to_source() if node is not None else None
        if src and source_extra:
            src.update(source_extra)
        return Field(value=value, raw=raw, confidence=confidence, source=src,
                     normalized=normalized, validation=validation, warning=warning)

    @staticmethod
    def missing(source_extra: dict | None = None) -> Field:
        return Field(value=None, raw=None, confidence=0.0, source=source_extra,
                     validation="not_found", warning="W_FIELD_NOT_FOUND")
