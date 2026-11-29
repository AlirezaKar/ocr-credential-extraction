from dataclasses import dataclass
from typing import Protocol

import numpy as np


@dataclass(frozen=True)
class OCRResult:
    text: str
    confidence: float | None = None


class OCREngine(Protocol):
    def recognize(self, image: np.ndarray, *, language: str, profile: str) -> OCRResult:
        """Recognize a configured field crop without logging its contents."""
        ...
