from .base import Extractor, ExtractionContext, ExtractionResult, Field
from .registry import register, get_extractor, available
import dococr.extractors.national_id  # noqa: F401  (side-effect: registration)
import dococr.extractors.driving_license  # noqa: F401  (side-effect: registration)
