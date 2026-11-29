"""Find a Persian-capable font for the fictional example generators."""

import os
import sys
from pathlib import Path

from PIL import ImageFont

DEFAULT_FONT = Path(__file__).resolve().parent / "assets" / "DejaVuSans.ttf"


def _system_fonts() -> tuple[Path, ...]:
    """Fallbacks for source checkouts where the bundled font is unavailable."""
    if os.name == "nt":
        windows = Path(os.environ.get("WINDIR") or os.environ.get("SystemRoot") or "C:/Windows")
        return tuple(windows / "Fonts" / name for name in ("arial.ttf", "tahoma.ttf"))
    if sys.platform == "darwin":
        return (
            Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
            Path("/Library/Fonts/Arial Unicode.ttf"),
        )
    return (
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/dejavu/DejaVuSans.ttf"),
    )


def resolve_font(font_path: str | Path | None = None) -> Path:
    """Return a loadable font path: explicit argument, environment, then defaults.

    An invalid explicit override is an error, rather than silently using a
    different font. The user is responsible for choosing a font with Persian
    glyphs when overriding the bundled DejaVu Sans.
    """
    env_font = os.environ.get("DOC_OCR_TEST_FONT")
    if font_path is not None:
        candidates = (Path(font_path).expanduser(),)
        source = "--font"
    elif env_font:
        candidates = (Path(env_font).expanduser(),)
        source = "DOC_OCR_TEST_FONT"
    else:
        candidates = (DEFAULT_FONT, *_system_fonts())
        source = None

    for candidate in candidates:
        if not candidate.is_file():
            continue
        try:
            ImageFont.truetype(str(candidate), 24, layout_engine=ImageFont.Layout.BASIC)
        except OSError:
            continue
        return candidate

    if source:
        raise OSError(
            f"Could not load the font specified by {source}. "
            "Supply a readable Persian-capable font with --font PATH or DOC_OCR_TEST_FONT."
        )
    raise OSError(
        "No usable Persian-capable font was found. Restore examples/assets/DejaVuSans.ttf "
        "or supply a readable Persian-capable font with --font PATH or DOC_OCR_TEST_FONT."
    )
