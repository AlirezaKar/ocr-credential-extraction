import cv2
import numpy as np
import pymupdf
from PIL import Image

from document_ocr.config import Settings
from document_ocr.errors import ErrorCode
from document_ocr.input.loader import iter_pages, load_document


def test_exif_orientation_and_transparency(tmp_path):
    rgb = Image.new("RGB", (80, 40), (100, 120, 130))
    exif = Image.Exif()
    exif[274] = 6
    path = tmp_path / "photo.jpg"
    rgb.save(path, exif=exif)
    page = next(load_document(path, Settings()))
    assert page.error is None
    assert page.image.shape == (80, 40, 3)
    transparent = tmp_path / "transparent.png"
    Image.new("RGBA", (20, 20), (0, 0, 0, 0)).save(transparent)
    page = next(load_document(transparent, Settings()))
    assert np.all(page.image == 255)


def test_pdf_pages_are_rendered_individually(tmp_path):
    path = tmp_path / "two-pages.pdf"
    document = pymupdf.open()
    for text in ("one", "two"):
        page = document.new_page(width=200, height=100)
        page.insert_text((10, 40), text)
    document.save(path)
    document.close()
    pages = list(load_document(path, Settings(pdf_dpi=72)))
    assert [page.page_number for page in pages] == [1, 2]
    assert all(page.error is None and page.image.shape == (100, 200, 3) for page in pages)
    assert not np.array_equal(pages[0].image, pages[1].image)


def test_input_failures_and_pixel_limit(tmp_path):
    missing = next(load_document(tmp_path / "missing.jpg", Settings()))
    assert missing.error.code == ErrorCode.INPUT_READ_FAILURE
    empty = tmp_path / "empty.png"
    empty.write_bytes(b"")
    assert next(load_document(empty, Settings())).error.code == ErrorCode.INPUT_READ_FAILURE
    unknown = tmp_path / "data.txt"
    unknown.write_text("not a document")
    assert next(load_document(unknown, Settings())).error.code == ErrorCode.UNSUPPORTED_FILE_TYPE
    corrupt = tmp_path / "bad.pdf"
    corrupt.write_bytes(b"%PDF corrupt")
    assert next(load_document(corrupt, Settings())).error.code == ErrorCode.PDF_RENDERING_FAILURE
    image = tmp_path / "large.png"
    cv2.imwrite(str(image), np.zeros((100, 100, 3), np.uint8))
    assert (
        next(load_document(image, Settings(max_image_pixels=100))).error.code
        == ErrorCode.INPUT_READ_FAILURE
    )


def test_directory_ignores_unrelated_files_and_continues(tmp_path):
    cv2.imwrite(str(tmp_path / "ok.png"), np.zeros((20, 30, 3), np.uint8))
    (tmp_path / "ignore.txt").write_text("x")
    pages = list(iter_pages([tmp_path, tmp_path / "missing.jpg"], Settings()))
    assert len(pages) == 2
    assert pages[0].filename == "ok.png"
    assert pages[1].error.code == ErrorCode.INPUT_READ_FAILURE
    assert "/" not in pages[0].filename


def test_pdf_page_render_failure_does_not_stop_later_pages(tmp_path):
    path = tmp_path / "mixed.pdf"
    document = pymupdf.open()
    document.new_page(width=10000, height=10000)
    document.new_page(width=80, height=80)
    document.save(path)
    document.close()
    pages = list(load_document(path, Settings(pdf_dpi=72, max_image_pixels=10000)))
    assert len(pages) == 2
    assert pages[0].error.code == ErrorCode.PDF_RENDERING_FAILURE
    assert pages[1].error is None
    assert pages[1].page_number == 2


def test_unexpected_decoder_error_does_not_break_the_batch(tmp_path, monkeypatch):
    from document_ocr.input import loader

    real_open = loader.Image.open
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"anything")
    good = tmp_path / "good.png"
    assert cv2.imwrite(str(good), np.zeros((20, 20, 3), np.uint8))

    def open_with_error(path, *args, **kwargs):
        if path == bad:
            raise RuntimeError("private decoder information")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(loader.Image, "open", open_with_error)
    pages = list(iter_pages([bad, good], Settings()))
    assert pages[0].error.code == ErrorCode.INPUT_READ_FAILURE
    assert "private decoder" not in pages[0].error.message
    assert pages[1].error is None


def test_safe_filename_removes_control_and_bidirectional_markers():
    from document_ocr.input.loader import safe_filename

    assert safe_filename("/private/a\n\u202eb.jpg") == "a__b.jpg"
