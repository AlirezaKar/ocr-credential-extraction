"""Create fictional Persian-text crops for an optional local OCR smoke test.

The test extras provide arabic-reshaper and python-bidi. A Persian-capable
font is included; --font or DOC_OCR_TEST_FONT can select a different one.
"""

import argparse
from pathlib import Path

import arabic_reshaper
from bidi.algorithm import get_display
from PIL import Image, ImageDraw, ImageFont

if __package__:
    from ._fonts import resolve_font
else:
    from _fonts import resolve_font

PERSIAN_TEXT = "متن آزمایشی"
PERSIAN_DIGITS = "۰۰۸۴۵۷۵۹۴۸"  # Fictional, generated value; not a real sample.


def draw_crop(text: str, font_path: str | Path | None = None) -> Image.Image:
    # The text is shaped and reordered below; do not let libraqm reorder it again.
    font = ImageFont.truetype(
        str(resolve_font(font_path)), 65, layout_engine=ImageFont.Layout.BASIC
    )
    image = Image.new("RGB", (800, 130), "white")
    # Shape and arrange RTL text explicitly so the fixture works even without libraqm.
    shaped = get_display(arabic_reshaper.reshape(text))
    ImageDraw.Draw(image).text((30, 12), shaped, fill="black", font=font)
    return image


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("outputs/persian_crops"))
    parser.add_argument("--font", type=Path, help="Persian-capable font (or set DOC_OCR_TEST_FONT)")
    args = parser.parse_args()
    try:
        font = resolve_font(args.font)
        args.output.mkdir(parents=True, exist_ok=True, mode=0o700)
        draw_crop(PERSIAN_TEXT, font).save(args.output / "persian_text.png")
        draw_crop(PERSIAN_DIGITS, font).save(args.output / "persian_digits.png")
    except OSError as exc:
        raise SystemExit(str(exc)) from None
    print("Generated two fictional test crops.")


if __name__ == "__main__":
    main()
