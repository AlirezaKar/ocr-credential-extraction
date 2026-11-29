import re
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from pydantic import ValidationError

from document_ocr.errors import DocumentError, ErrorCode
from document_ocr.templates.schema import TemplateConfig


@dataclass(frozen=True)
class RegisteredTemplate:
    config: TemplateConfig
    path: Path
    reference: np.ndarray | None


class TemplateRegistry:
    def __init__(self, templates: list[RegisteredTemplate]):
        self._templates: dict[str, RegisteredTemplate] = {}
        for template in templates:
            name = template.config.template_id
            if name in self._templates:
                raise DocumentError(
                    ErrorCode.INVALID_TEMPLATE_CONFIGURATION, "Duplicate template ID."
                )
            self._templates[name] = template

    @classmethod
    def load(cls, directory: str | Path | None = None) -> "TemplateRegistry":
        root = Path(directory) if directory is not None else Path(__file__).parent / "configs"
        if not root.is_dir():
            raise DocumentError(
                ErrorCode.INVALID_TEMPLATE_CONFIGURATION,
                "Template directory does not exist or is not readable.",
            )
        templates = []
        try:
            paths = sorted(root.glob("*.json"))
            if not paths:
                raise DocumentError(
                    ErrorCode.INVALID_TEMPLATE_CONFIGURATION,
                    "Template directory contains no JSON configurations.",
                )
            for path in paths:
                if path.stat().st_size > 1_000_000:
                    raise ValueError("template configuration is too large")
                config = TemplateConfig.model_validate_json(path.read_text(encoding="utf-8"))
                reference = None
                if config.matching.reference_image:
                    asset = (path.parent / config.matching.reference_image).resolve()
                    if not asset.is_relative_to(path.parent.resolve()) or not asset.is_file():
                        raise ValueError(
                            "reference image is missing or outside the template directory"
                        )
                    if asset.stat().st_size > 50_000_000:
                        raise ValueError("reference asset is too large")
                    # Inspect the image header before allocating the decoded pixel buffer.
                    with Image.open(asset) as header:
                        if header.format not in ("JPEG", "PNG") or header.size != (
                            config.reference_width,
                            config.reference_height,
                        ):
                            raise ValueError("reference image dimensions or format are invalid")
                    # Decode without passing a potentially Unicode path to OpenCV.
                    data = asset.read_bytes()
                    reference = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
                    if reference is None or reference.shape[:2] != (
                        config.reference_height,
                        config.reference_width,
                    ):
                        raise ValueError(
                            "reference image must decode and match reference dimensions"
                        )
                    for anchor in config.matching.anchors:
                        x1, y1, x2, y2 = anchor.roi
                        if (
                            float(cv2.cvtColor(reference[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY).std())
                            < 5
                        ):
                            raise ValueError(
                                "reference anchors must contain distinctive, non-uniform visual features"
                            )
                templates.append(RegisteredTemplate(config, path, reference))
        except DocumentError:
            raise
        except ValidationError as exc:
            issue = exc.errors(include_input=False, include_context=False, include_url=False)[0]
            # Show a safe schema location/type, never the rejected input value.
            parts = [
                str(part) for part in issue["loc"] if re.fullmatch(r"[a-zA-Z0-9_]{1,64}", str(part))
            ]
            location = ".".join(parts) or "root"
            error_type = (
                issue["type"] if re.fullmatch(r"[a-z_]{1,64}", issue["type"]) else "invalid"
            )
            raise DocumentError(
                ErrorCode.INVALID_TEMPLATE_CONFIGURATION,
                f"Invalid template configuration at {location} ({error_type}); check the schema and ROIs.",
            ) from exc
        except (
            OSError,
            ValueError,
            Image.DecompressionBombError,
            cv2.error,
        ) as exc:
            # Do not echo file contents, OCR values, or filesystem paths into logs.
            raise DocumentError(
                ErrorCode.INVALID_TEMPLATE_CONFIGURATION,
                "Invalid template configuration or reference asset. Check the template schema and ROIs.",
            ) from exc
        return cls(templates)

    def get(self, template_id: str) -> RegisteredTemplate:
        try:
            return self._templates[template_id]
        except KeyError as exc:
            raise DocumentError(
                ErrorCode.TEMPLATE_NOT_FOUND, "The requested template was not found."
            ) from exc

    def list(self) -> list[RegisteredTemplate]:
        return list(self._templates.values())
