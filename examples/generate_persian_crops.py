"""Create fictional Persian-text crops for an optional local OCR smoke test.

The test extras provide arabic-reshaper and python-bidi. Supply a font with
Persian glyphs via --font if DejaVu Sans is not installed at the default path.
"""

import argparse
from pathlib import Path

import arabic_reshaper
from bidi.algorithm import get_display
from PIL import Image, ImageDraw, ImageFont

PERSIAN_TEXT = "متن آزمایشی"
PERSIAN_DIGITS = "۰۰۸۴۵۷۵۹۴۸"  # Fictional, generated value; not a real sample.
DEFAULT_FONT = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")


def draw_crop(text: str, font_path: Path) -> Image.Image:
    font = ImageFont.truetype(str(font_path), 65)
    image = Image.new("RGB", (800, 130), "white")
    # Shape and arrange RTL text explicitly so the fixture works even without libraqm.
    shaped = get_display(arabic_reshaper.reshape(text))
    ImageDraw.Draw(image).text((30, 12), shaped, fill="black", font=font)
    return image


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("outputs/persian_crops"))
    parser.add_argument("--font", type=Path, default=DEFAULT_FONT)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True, mode=0o700)
    draw_crop(PERSIAN_TEXT, args.font).save(args.output / "persian_text.png")
    draw_crop(PERSIAN_DIGITS, args.font).save(args.output / "persian_digits.png")
    print("Generated two fictional test crops.")


if __name__ == "__main__":
    main()
