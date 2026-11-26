"""dococr — Iranian identity & vehicle document OCR pipeline."""
__version__ = "0.1.0"
SCHEMA_VERSION = "1.1.0"

from .pipeline import process  # noqa: E402

__all__ = ["process", "__version__", "SCHEMA_VERSION"]
