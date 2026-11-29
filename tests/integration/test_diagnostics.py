import json
import os

import cv2
import pytest

from document_ocr import cli, diagnostics


def test_preprocessing_is_independent_and_does_not_save_images_by_default(
    tmp_path, sample, monkeypatch, capsys
):
    path = tmp_path / "fixture.png"
    assert cv2.imwrite(str(path), sample)

    def no_ocr(*args):
        raise AssertionError("preprocessing must not construct an OCR engine")

    monkeypatch.setattr(cli, "HezarOCREngine", no_ocr)
    result_code = cli.main(
        [
            "test",
            "preprocess",
            str(path),
            "--template",
            "synthetic_card_front",
            "--alignment",
            "skip",
        ]
    )
    assert result_code == 0
    result = json.loads(capsys.readouterr().out)
    assert result["stage"] == "preprocessing"
    assert result["summary"] == {"total": 1, "passed": 1, "failed": 0}
    page = result["results"][0]
    assert page["status"] == "passed"
    assert page["fields"]["name"]["operations"] == ["grayscale"]
    assert "processed_artifact" not in page["fields"]["name"]
    assert "alignment_not_verified" in page["warnings"]
    assert list(tmp_path.glob("dococr-*")) == []


def test_explicit_debug_crops_feed_processing_with_template_rules(
    tmp_path, sample, engine, monkeypatch, capsys
):
    image = tmp_path / "fictional.png"
    debug = tmp_path / "debug"
    assert cv2.imwrite(str(image), sample)
    code = cli.main(
        [
            "test",
            "preprocess",
            str(image),
            "--template",
            "synthetic_card_front",
            "--alignment",
            "skip",
            "--debug-dir",
            str(debug),
        ]
    )
    assert code == 0
    result = json.loads(capsys.readouterr().out)
    relative_crop = result["results"][0]["fields"]["national_id"]["processed_artifact"]
    crop = debug / relative_crop
    assert crop.is_file()
    if os.name != "nt":
        assert os.stat(crop).st_mode & 0o777 == 0o600
    monkeypatch.setattr(cli, "HezarOCREngine", lambda *args: engine)
    code = cli.main(
        [
            "test",
            "process",
            str(crop),
            "--template",
            "synthetic_card_front",
            "--field",
            "national_id",
        ]
    )
    assert code == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "passed" and result["field"] == "national_id"
    assert result["result"]["value"] == "0084575948"
    assert result["result"]["validation"] == "passed"
    assert result["result"]["attempts"][0]["preprocessing"] == []
    assert len(engine.calls) == 1


def test_processing_one_crop_needs_no_template_or_truth(
    tmp_path, sample, engine, monkeypatch, capsys
):
    path = tmp_path / "crop.png"
    assert cv2.imwrite(str(path), sample[:50, :100])
    monkeypatch.setattr(cli, "HezarOCREngine", lambda *args: engine)
    monkeypatch.setattr(
        cli.TemplateRegistry,
        "load",
        lambda *args: (_ for _ in ()).throw(AssertionError("no registry")),
    )
    assert cli.main(["test", "process", str(path), "--profile", "numeric"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["stage"] == "processing" and payload["status"] == "passed"
    assert payload["result"]["validation"] == "not_configured"
    assert payload["result"]["review_required"]


def test_preprocessing_failures_are_isolated_and_logged_without_private_data(
    tmp_path, sample, monkeypatch, capsys, private_test_logs
):
    path = tmp_path / "sensitive-name.png"
    assert cv2.imwrite(str(path), sample)

    def fail(image, config, warnings):
        raise ValueError("SECRET OCR VALUE SHOULD NEVER BE LOGGED")

    monkeypatch.setattr(diagnostics, "preprocess", fail)
    assert (
        cli.main(
            [
                "test",
                "preprocess",
                str(path),
                "--template",
                "synthetic_card_front",
                "--alignment",
                "skip",
            ]
        )
        == 1
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["summary"] == {"total": 1, "passed": 0, "failed": 1}
    assert all(
        item["error"]["code"] == "roi_extraction_failure"
        for item in payload["results"][0]["fields"].values()
    )
    logs = (private_test_logs / "document-ocr.jsonl").read_text()
    assert "diagnostic.field_preprocess_failed" in logs and '"type":"ValueError"' in logs
    assert "SECRET OCR VALUE" not in logs and "sensitive-name.png" not in logs


def test_processing_failure_is_sanitized_and_logged(
    tmp_path, sample, monkeypatch, capsys, private_test_logs
):
    class FailingEngine:
        def recognize(self, image, *, language, profile):
            raise RuntimeError("PERSONAL SECRET 123")

    path = tmp_path / "private-name.png"
    assert cv2.imwrite(str(path), sample[:50, :100])
    monkeypatch.setattr(cli, "HezarOCREngine", lambda *args: FailingEngine())
    assert cli.main(["test", "process", str(path)]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "failed" and payload["result"]["error"]["code"] == "ocr_failure"
    logs = (private_test_logs / "document-ocr.jsonl").read_text()
    assert "field.ocr_failed" in logs and '"type":"RuntimeError"' in logs
    assert "PERSONAL SECRET" not in logs and "private-name.png" not in logs


def test_evaluation_self_test_is_independent_of_models_and_files(monkeypatch, capsys):
    monkeypatch.setattr(
        cli, "HezarOCREngine", lambda *_: (_ for _ in ()).throw(AssertionError("no OCR"))
    )
    assert cli.main(["test", "evaluate"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "passed" and payload["fixture"] == "built_in_synthetic"
    assert payload["report"]["overall"]["exact_field_match"]["matched"] == 1
    assert payload["report"]["overall"]["character_error_rate"]["edits"] == 1


def test_evaluation_test_checks_both_paths_and_logs_failure(tmp_path, capsys, private_test_logs):
    assert cli.main(["test", "evaluate", "--truth", "secret_truth.json"]) == 1
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "invalid_configuration"
    logs = (private_test_logs / "document-ocr.jsonl").read_text()
    assert "command.failed" in logs and "secret_truth.json" not in logs


def test_invalid_arguments_also_create_a_safe_log(tmp_path, capsys):
    log_dir = tmp_path / "custom-logs"
    with pytest.raises(SystemExit):
        cli.main(["--log-dir", str(log_dir), "not-a-command"])
    events = [
        json.loads(line) for line in (log_dir / "document-ocr.jsonl").read_text().splitlines()
    ]
    assert events[-1]["event"] == "command.invalid_arguments"
    assert "not-a-command" not in json.dumps(events)
    assert capsys.readouterr().err


@pytest.mark.skipif(os.name == "nt", reason="POSIX mode bits do not describe Windows ACLs")
def test_insecure_log_directory_stops_processing(tmp_path, capsys):
    log_dir = tmp_path / "shared"
    log_dir.mkdir(mode=0o755)
    os.chmod(log_dir, 0o755)
    assert cli.main(["test", "evaluate", "--log-dir", str(log_dir)]) == 1
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "logging_failure"
    assert os.stat(log_dir).st_mode & 0o777 == 0o755


def test_unusable_log_file_stops_processing(tmp_path, capsys):
    log_dir = tmp_path / "logs-as-directory"
    log_dir.mkdir(mode=0o700)
    (log_dir / "document-ocr.jsonl").mkdir()
    assert cli.main(["test", "evaluate", "--log-dir", str(log_dir)]) == 1
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "logging_failure"


def test_missing_model_is_an_actionable_processing_failure(
    tmp_path, sample, capsys, private_test_logs
):
    crop = tmp_path / "private-crop.png"
    assert cv2.imwrite(str(crop), sample[:50, :100])
    code = cli.main(["test", "process", str(crop), "--model-dir", str(tmp_path / "missing-model")])
    assert code == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["result"]["error"]["code"] == "ocr_failure"
    assert "local Hezar" in payload["result"]["error"]["message"]
    logs = (private_test_logs / "document-ocr.jsonl").read_text()
    assert (
        "field.ocr_failed" in logs
        and "missing-model" not in logs
        and "private-crop.png" not in logs
    )


def test_evaluation_stage_accepts_real_results_without_model(
    tmp_path, sample, engine, monkeypatch, capsys
):
    path = tmp_path / "fictional.png"
    assert cv2.imwrite(str(path), sample)
    monkeypatch.setattr(cli, "HezarOCREngine", lambda *args: engine)
    result_file = tmp_path / "results.json"
    assert (
        cli.main(
            [
                "extract",
                str(path),
                "--template",
                "synthetic_card_front",
                "--alignment",
                "skip",
                "--output",
                str(result_file),
            ]
        )
        == 2
    )
    truth = {
        "dataset": "fixture",
        "samples": [
            {
                "filename": "fictional.png",
                "template_id": "synthetic_card_front",
                "condition": "synthetic",
                "fields": {"national_id": "0084575948"},
            }
        ],
    }
    truth_file = tmp_path / "truth.json"
    truth_file.write_text(json.dumps(truth))
    monkeypatch.setattr(
        cli, "HezarOCREngine", lambda *_: (_ for _ in ()).throw(AssertionError("no OCR"))
    )
    assert (
        cli.main(["test", "evaluate", "--truth", str(truth_file), "--results", str(result_file)])
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["stage"] == "evaluation" and payload["status"] == "passed"
    assert payload["report"]["overall"]["exact_field_match"]["matched"] == 1
