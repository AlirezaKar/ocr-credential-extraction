"""Incremental image and PDF loading; all processing remains local."""

import os
import re
import time
import unicodedata
import warnings
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import pymupdf
from PIL import Image, ImageOps

from document_ocr.config import Settings
from document_ocr.errors import DocumentError, ErrorCode

SUPPORTED = {".jpg", ".jpeg", ".png", ".pdf"}


@dataclass
class InputPage:
    filename: str
    page_number: int
    kind: str
    image: np.ndarray | None
    load_ms: float
    error: DocumentError | None = None


def safe_filename(path: str | Path) -> str:
    # The schema never exposes the caller's full filesystem path or control characters.
    name = Path(path).name
    name = re.sub(r"[\x00-\x1f\x7f\\]", "_", name)
    name = "".join("_" if unicodedata.category(char).startswith("C") else char for char in name)
    return name[:255] or "input"


def _elapsed(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 3)


def _failure(
    path: Path,
    kind: str,
    page: int,
    start: float,
    code: ErrorCode,
    message: str,
    cause: Exception | None = None,
) -> InputPage:
    error = DocumentError(code, message)
    # Preserve the exception type/locations for sanitized diagnostic logging only.
    error.__cause__ = cause
    return InputPage(safe_filename(path), page, kind, None, _elapsed(start), error)


def load_document(path: str | Path, settings: Settings) -> Iterator[InputPage]:
    path = Path(path)
    start = time.perf_counter()
    suffix = path.suffix.lower()
    kind = "pdf" if suffix == ".pdf" else "image"
    try:
        if not path.is_file() or path.stat().st_size == 0:
            yield _failure(
                path,
                kind,
                1,
                start,
                ErrorCode.INPUT_READ_FAILURE,
                "Input is missing, empty, or not a readable file.",
            )
            return
    except OSError as exc:
        yield _failure(
            path,
            kind,
            1,
            start,
            ErrorCode.INPUT_READ_FAILURE,
            "Input is missing, empty, or not a readable file.",
            cause=exc,
        )
        return
    if suffix not in SUPPORTED:
        yield _failure(
            path,
            kind,
            1,
            start,
            ErrorCode.UNSUPPORTED_FILE_TYPE,
            "Supported inputs are JPEG, PNG, and PDF.",
        )
        return
    if suffix != ".pdf":
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(path) as source:
                    if source.format not in ("JPEG", "PNG"):
                        raise ValueError("unexpected image format")
                    if source.width * source.height > settings.max_image_pixels:
                        raise ValueError("image exceeds pixel limit")
                    oriented = ImageOps.exif_transpose(source)
                    # Composite transparency on white rather than dropping the alpha channel.
                    if "A" in oriented.getbands() or "transparency" in oriented.info:
                        rgba = oriented.convert("RGBA")
                        background = Image.new("RGBA", rgba.size, "white")
                        rgb = Image.alpha_composite(background, rgba).convert("RGB")
                    else:
                        rgb = oriented.convert("RGB")
                    image = cv2.cvtColor(np.asarray(rgb), cv2.COLOR_RGB2BGR)
                    if image.size == 0:
                        raise ValueError("empty image")
            yield InputPage(safe_filename(path), 1, "image", image, _elapsed(start))
        except Exception as exc:
            # Decoder exceptions vary by library and format. Isolate the bad file
            # and never expose exception text that might contain document data.
            yield _failure(
                path,
                kind,
                1,
                start,
                ErrorCode.INPUT_READ_FAILURE,
                "Image could not be decoded or exceeds the configured pixel limit.",
                cause=exc,
            )
        return

    document = None
    try:
        document = pymupdf.open(path)
        needs_password = document.needs_pass
        page_count = document.page_count
    except Exception as exc:
        if document is not None:
            try:
                document.close()
            except Exception:
                pass
        yield _failure(
            path,
            "pdf",
            1,
            start,
            ErrorCode.PDF_RENDERING_FAILURE,
            "PDF could not be opened or rendered.",
            cause=exc,
        )
        return
    with document:
        if needs_password or page_count == 0:
            yield _failure(
                path,
                "pdf",
                1,
                start,
                ErrorCode.PDF_RENDERING_FAILURE,
                "PDF is encrypted or contains no pages.",
            )
            return
        for index in range(page_count):
            page_start = time.perf_counter()
            try:
                page = document.load_page(index)
                scale = settings.pdf_dpi / 72
                # Check before allocating a potentially enormous render buffer.
                width = int(page.rect.width * scale + 1)
                height = int(page.rect.height * scale + 1)
                if width <= 0 or height <= 0 or width * height > settings.max_image_pixels:
                    raise ValueError("PDF page exceeds pixel limit")
                pixmap = page.get_pixmap(
                    matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False
                )
                rgb = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(
                    pixmap.height, pixmap.width, 3
                )
                image = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
                # Include opening overhead once; subsequent pages report their own render time.
                load_ms = _elapsed(start if index == 0 else page_start)
                yield InputPage(safe_filename(path), index + 1, "pdf", image, load_ms)
            except Exception as exc:
                yield _failure(
                    path,
                    "pdf",
                    index + 1,
                    page_start,
                    ErrorCode.PDF_RENDERING_FAILURE,
                    "PDF page could not be rendered or exceeds the configured pixel limit.",
                    cause=exc,
                )


def iter_pages(inputs: Iterable[str | Path], settings: Settings) -> Iterator[InputPage]:
    """Expand directories non-recursively and yield one page at a time."""
    for item in inputs:
        path = Path(item)
        if not path.is_dir():
            yield from load_document(path, settings)
            continue
        start = time.perf_counter()
        found = False
        try:
            with os.scandir(path) as entries:
                for entry in entries:
                    if entry.is_file() and Path(entry.name).suffix.lower() in SUPPORTED:
                        found = True
                        yield from load_document(entry.path, settings)
        except OSError as exc:
            yield _failure(
                path,
                "image",
                1,
                start,
                ErrorCode.INPUT_READ_FAILURE,
                "Input directory could not be read.",
                cause=exc,
            )
            continue
        if not found:
            yield _failure(
                path,
                "image",
                1,
                start,
                ErrorCode.INPUT_READ_FAILURE,
                "Input directory contains no supported documents.",
            )
