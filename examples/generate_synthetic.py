"""Generate a fictional sample; it is NOT an Iranian credential layout.

Without an output path, writes the checked-in blank reference. With a path,
writes a filled sample. No real names, IDs or photographs are used. Generating
the filled card uses the test extras and a font with Persian glyphs.
"""

import argparse
import os
import sys
from pathlib import Path

import cv2
import numpy as np

if __package__:
    from ._fonts import resolve_font
else:
    from _fonts import resolve_font

W, H = 1000, 630
# Entirely fictional values. The date uses ASCII digits and punctuation.
VALUES = (("متن آزمایشی", 177, 40), ("۰۰۸۴۵۷۵۹۴۸", 287, 40), ("1403/12/30", 397, 36))


def draw_reference() -> np.ndarray:
    image = np.full((H, W, 3), (231, 240, 244), dtype=np.uint8)
    # Repeatable geometric features make auto-identification testable without PII.
    for y in range(105, H - 10, 35):
        for x in range(15, W - 10, 35):
            cv2.circle(image, (x, y), 2, (195, 213, 218), -1)
    cv2.rectangle(image, (7, 7), (W - 8, H - 8), (76, 111, 118), 5)
    cv2.rectangle(image, (25, 25), (975, 100), (51, 81, 97), -1)
    cv2.putText(
        image,
        "SYNTHETIC SAMPLE - NOT AN ID",
        (50, 76),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.12,
        (255, 255, 255),
        2,
        cv2.LINE_AA,
    )
    cv2.rectangle(image, (48, 140), (255, 355), (120, 150, 156), 3)
    for i in range(5):
        for j in range(5):
            if (i * 7 + j * 3) % 4 != 0:
                cv2.rectangle(
                    image,
                    (65 + i * 36, 155 + j * 36),
                    (82 + i * 36, 172 + j * 36),
                    (62, 91, 105),
                    -1,
                )
    for label, top in (("NAME", 175), ("NATIONAL ID", 285), ("BIRTH DATE", 395)):
        cv2.putText(
            image,
            label,
            (330, top - 13),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            (53, 77, 85),
            1,
            cv2.LINE_AA,
        )
        # A clean blank field with borders outside the single-line text ROIs.
        cv2.rectangle(image, (330, top), (925, top + 60), (255, 255, 255), -1)
        cv2.rectangle(image, (330, top), (925, top + 60), (185, 201, 204), 2)
    cv2.putText(
        image, "DEMO ONLY", (50, 535), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (90, 123, 128), 2, cv2.LINE_AA
    )
    cv2.line(image, (330, 510), (925, 510), (116, 147, 150), 2)
    return image


def draw_sample(font_path: str | Path | None = None) -> np.ndarray:
    import arabic_reshaper
    from bidi.algorithm import get_display
    from PIL import Image, ImageDraw, ImageFont

    font_path = resolve_font(font_path)
    image = Image.fromarray(cv2.cvtColor(draw_reference(), cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(image)
    for value, top, font_size in VALUES:
        # BASIC avoids a second shaping/RTL pass on Pillow builds with libraqm.
        font = ImageFont.truetype(str(font_path), font_size, layout_engine=ImageFont.Layout.BASIC)
        # Explicit shaping/RTL ordering also works on Pillow builds without libraqm.
        displayed = get_display(arabic_reshaper.reshape(value))
        left, upper, right, lower = draw.textbbox((0, 0), displayed, font=font)
        x = 910 - (right - left) - 8 - left
        y = top + (56 - (lower - upper)) // 2 - upper
        draw.text((x, y), displayed, fill=(20, 20, 20), font=font)
    return cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR)


def main() -> None:
    if os.name == "nt":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except (AttributeError, OSError, ValueError):
            pass
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path)
    parser.add_argument("--font", type=Path, help="Persian-capable font (or set DOC_OCR_TEST_FONT)")
    args = parser.parse_args()
    target = args.output or (
        Path(__file__).resolve().parents[1]
        / "src/document_ocr/templates/configs/assets/synthetic_reference.png"
    )
    try:
        image = draw_sample(args.font) if args.output else draw_reference()
    except ImportError:
        raise SystemExit(
            "Install the test extras: python -m pip install -r requirements.txt"
        ) from None
    except OSError as exc:
        raise SystemExit(str(exc)) from None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        # OpenCV's direct filename APIs can fail on Unicode Windows paths.
        ok, encoded = cv2.imencode(target.suffix.lower(), image)
        if not ok:
            raise OSError("image encoding failed")
        target.write_bytes(encoded.tobytes())
    except (OSError, cv2.error):
        raise SystemExit("Could not write the synthetic image") from None
    print(f"Wrote fictional synthetic image: {target}")


if __name__ == "__main__":
    main()
