from types import SimpleNamespace

import pytest

from document_ocr import menu
from document_ocr.ocr.hezar import MODEL_FILES


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.delenv("DOC_OCR_HEZAR_MODEL_DIR", raising=False)
    instance = menu.AppMenu(tmp_path)
    instance.uploads.mkdir()
    return instance


def _answers(monkeypatch, *values):
    responses = iter(values)
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(responses))


def _model_files(directory):
    for name in MODEL_FILES:
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture")


def test_choose_inputs_filters_sorts_and_validates_multiple_choices(app, monkeypatch, capsys):
    for name in ("z.JPEG", "a.pdf", "نمونه & 100%! .png", "ignored.txt"):
        (app.uploads / name).write_bytes(b"fixture")
    (app.uploads / "directory.png").mkdir()
    outside = app.root / "outside.pdf"
    outside.write_bytes(b"fixture")
    try:
        (app.uploads / "link.pdf").symlink_to(outside)
    except (OSError, NotImplementedError):
        pass  # Windows may not allow symlinks without Developer Mode.

    files = sorted(
        (app.uploads / name for name in ("z.JPEG", "a.pdf", "نمونه & 100%! .png")),
        key=lambda path: (path.name.casefold(), path.name),
    )
    _answers(monkeypatch, "bad", "0,1", "2, 1, 2")
    app._choose_inputs()
    assert app.selected == [files[1], files[0]]
    output = capsys.readouterr().out
    assert output.count("Invalid selection") == 2
    assert (
        "ignored.txt" not in output and "directory.png" not in output and "link.pdf" not in output
    )
    assert "نمونه & 100%! .png" in output

    _answers(monkeypatch, "all", "0")
    app._choose_inputs()
    assert app.selected == files
    app._choose_inputs()
    assert app.selected == files  # Cancelling preserves the previous selection.


def test_empty_uploads_and_missing_selection_are_actionable(app, capsys):
    app._choose_inputs()
    app._preprocess()
    output = capsys.readouterr().out
    assert "No PNG, JPG, JPEG or PDF files" in output
    assert "No input selected" in output

    missing = app.uploads / "missing.png"
    app.selected = [missing]
    assert not app._inputs_ready()
    assert "Select files again" in capsys.readouterr().out


def test_crop_requires_single_image_and_local_model(app, monkeypatch, capsys):
    image = app.uploads / "crop & 100%! .png"
    second = app.uploads / "second.jpg"
    pdf = app.uploads / "page.pdf"
    for path in (image, second, pdf):
        path.write_bytes(b"fixture")
    calls = []
    monkeypatch.setattr(app, "_run_cli", calls.append)

    app.selected = [pdf]
    app._process_crop()
    app.selected = [image, second]
    app._process_crop()
    assert not calls
    assert capsys.readouterr().out.count("exactly one") == 2

    app.selected = [image]
    app._process_crop()
    assert not calls
    assert "Local Hezar model files are missing" in capsys.readouterr().out
    _model_files(app.model_dir)
    app.profile = "numeric"
    app._process_crop()
    assert calls == [
        [
            "test",
            "process",
            str(image),
            "--profile",
            "numeric",
            "--model-dir",
            str(app.model_dir),
        ]
    ]


def test_page_commands_support_multiple_files_and_template_settings(app, monkeypatch):
    image = app.uploads / "first.png"
    pdf = app.uploads / "second.PDF"
    image.write_bytes(b"image")
    pdf.write_bytes(b"pdf")
    app.selected = [image, pdf]
    app.templates_dir = app.root / "custom templates"
    app.template = "auto"
    app.alignment = "skip"
    _model_files(app.model_dir)
    calls = []
    monkeypatch.setattr(app, "_run_cli", calls.append)
    app._preprocess()
    app._extract()
    app._list_templates()
    options = ["--auto", "--templates", str(app.templates_dir), "--alignment", "skip"]
    assert calls == [
        ["test", "preprocess", str(image), str(pdf), *options],
        ["extract", str(image), str(pdf), *options, "--model-dir", str(app.model_dir)],
        ["list-templates", "--templates", str(app.templates_dir)],
    ]
    app.template = "owner_layout"
    assert app._page_options() == [
        "--template",
        "owner_layout",
        "--templates",
        str(app.templates_dir),
        "--alignment",
        "skip",
    ]


def test_cli_runs_without_shell_and_explains_review_exit(app, monkeypatch, capsys):
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=2)

    monkeypatch.setattr(menu.subprocess, "run", fake_run)
    file = app.uploads / "input & 100%! .png"
    app._run_cli(["extract", str(file)])
    command, kwargs = calls[0]
    assert command == [menu.sys.executable, "-m", "document_ocr", "extract", str(file)]
    assert kwargs["cwd"] == app.root and kwargs["check"] is False
    assert not kwargs.get("shell", False)
    assert "requiring review (exit 2)" in capsys.readouterr().out

    app._run_cli(["test", "evaluate"])
    assert "Command failed (exit 2)" in capsys.readouterr().out


def test_settings_update_model_templates_alignment_and_profile(app, monkeypatch, capsys):
    _answers(
        monkeypatch,
        "1",
        '"model folder"',
        "2",
        "not valid",
        "2",
        "auto",
        "3",
        '"custom templates"',
        "4",
        "5",
        "2",
        "0",
    )
    app._settings()
    assert app.model_dir == app.root / "model folder"
    assert app.template == "auto"
    assert app.templates_dir == app.root / "custom templates"
    assert app.alignment == "skip" and app.profile == "numeric"
    output = capsys.readouterr().out
    assert "Invalid template ID" in output and "review is required" in output

    _answers(monkeypatch, "3", "-", "5", "4", "0")
    app._settings()
    assert app.templates_dir is None and app.profile == "alphanumeric"
    assert "does not support Latin letters" in capsys.readouterr().out


def test_model_directory_environment_override_is_resolved_relative_to_root(tmp_path, monkeypatch):
    monkeypatch.setenv("DOC_OCR_HEZAR_MODEL_DIR", "model from environment")
    assert menu.AppMenu(tmp_path).model_dir == tmp_path / "model from environment"


def test_run_rejects_uploads_path_that_is_a_file(tmp_path, capsys):
    (tmp_path / "uploads").write_text("not a directory", encoding="utf-8")
    assert menu.AppMenu(tmp_path).run() == 1
    assert "Could not create or open" in capsys.readouterr().out
