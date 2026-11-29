import pytest
from PIL import ImageFont

from examples import _fonts, generate_persian_crops, generate_synthetic


def test_bundled_font_is_used_and_contains_persian_glyphs(monkeypatch):
    monkeypatch.delenv("DOC_OCR_TEST_FONT", raising=False)
    assert _fonts.resolve_font() == _fonts.DEFAULT_FONT
    font = ImageFont.truetype(str(_fonts.DEFAULT_FONT), 32)
    missing = font.getmask("\U0010ffff")
    for char in "پژگکی۰":
        glyph = font.getmask(char)
        assert glyph.getbbox() is not None
        assert (glyph.size, bytes(glyph)) != (missing.size, bytes(missing))


def test_falls_back_after_missing_or_unloadable_default(tmp_path, monkeypatch):
    monkeypatch.delenv("DOC_OCR_TEST_FONT", raising=False)
    bundled = _fonts.DEFAULT_FONT
    corrupt = tmp_path / "corrupt.ttf"
    corrupt.write_bytes(b"not a font")
    monkeypatch.setattr(_fonts, "DEFAULT_FONT", corrupt)
    monkeypatch.setattr(_fonts, "_system_fonts", lambda: (tmp_path / "missing.ttf", bundled))
    assert _fonts.resolve_font() == bundled


def test_missing_all_fonts_gives_actionable_error(tmp_path, monkeypatch):
    monkeypatch.delenv("DOC_OCR_TEST_FONT", raising=False)
    monkeypatch.setattr(_fonts, "DEFAULT_FONT", tmp_path / "missing.ttf")
    monkeypatch.setattr(_fonts, "_system_fonts", lambda: ())
    with pytest.raises(OSError, match=r"--font PATH.*DOC_OCR_TEST_FONT"):
        _fonts.resolve_font()


def test_manual_rtl_rendering_uses_basic_layout_even_if_raqm_is_available(monkeypatch):
    monkeypatch.delenv("DOC_OCR_TEST_FONT", raising=False)
    real_truetype = ImageFont.truetype
    layouts = []

    def track_layout(*args, **kwargs):
        layouts.append(kwargs.get("layout_engine"))
        return real_truetype(*args, **kwargs)

    monkeypatch.setattr(ImageFont, "truetype", track_layout)
    generate_persian_crops.draw_crop(generate_persian_crops.PERSIAN_TEXT)
    generate_synthetic.draw_sample()
    assert layouts and all(layout == ImageFont.Layout.BASIC for layout in layouts)
