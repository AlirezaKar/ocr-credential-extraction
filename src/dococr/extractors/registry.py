"""(type, design, face) -> Extractor registry (spec §11.2)."""
from __future__ import annotations
from .base import Extractor

_REGISTRY: dict[tuple[str, str, str], Extractor] = {}


def register(cls: type[Extractor]) -> type[Extractor]:
    inst = cls()
    _REGISTRY[(inst.document_type, inst.design, inst.face)] = inst
    return cls


def get_extractor(doc_type: str, design: str, face: str) -> Extractor | None:
    return _REGISTRY.get((doc_type, design, face))


def available() -> list[tuple[str, str, str]]:
    return sorted(_REGISTRY)
