import json

import pytest

from document_ocr.errors import DocumentError
from document_ocr.evaluation import TruthManifest, edit_distance, evaluate, read_results
from document_ocr.schemas.output import (
    DocumentInfo,
    DocumentResult,
    FieldResult,
    Processing,
    Source,
)


def test_metrics_are_grouped_and_do_not_expose_ground_truth(tmp_path):
    manifest = TruthManifest.model_validate(
        {
            "dataset": "synthetic",
            "test_conditions": "fake data",
            "samples": [
                {
                    "filename": "one.png",
                    "page_number": 1,
                    "template_id": "card",
                    "condition": "scan",
                    "fields": {"id": "12345", "name": "private truth"},
                    "alignment_correct": True,
                },
                {
                    "filename": "two.png",
                    "page_number": 1,
                    "template_id": "card",
                    "condition": "blur",
                    "fields": {"id": "11111"},
                    "alignment_correct": False,
                },
            ],
        }
    )
    results = [
        DocumentResult(
            document_id="1",
            source=Source(filename="one.png", page_number=1),
            document=DocumentInfo(type="test", version="1", template_id="card"),
            status="accepted",
            fields={"id": FieldResult(value="12345"), "name": FieldResult(value="private truth")},
            processing=Processing(duration_ms=10, timings_ms={"ocr": 8}),
        ),
        DocumentResult(
            document_id="2",
            source=Source(filename="two.png", page_number=1),
            status="failed",
            processing=Processing(duration_ms=20, timings_ms={"ocr": 15}),
        ),
    ]
    report = evaluate(manifest, results)
    overall = report["overall"]
    assert overall["exact_field_match"] == {"matched": 2, "total": 3, "rate": 0.6667}
    assert overall["template_accuracy"]["rate"] == 0.5
    assert overall["alignment_success"]["rate"] == 0.5
    assert overall["failure_rate"] == 0.5
    assert overall["latency_ms"] == {"median": 15.0, "p95": 20.0}
    assert len(report["by_template_and_condition"]) == 2
    assert "private truth" not in json.dumps(report)
    assert edit_distance("kitten", "sitting") == 3
    jsonl = tmp_path / "results.jsonl"
    jsonl.write_text(
        "\n".join(
            json.dumps({"kind": "result", "result": r.model_dump(mode="json")}) for r in results
        )
        + '\n{"kind":"summary","summary":{}}\n',
        encoding="utf-8",
    )
    assert evaluate(manifest, read_results(jsonl, "jsonl"))["overall"] == overall


def test_missing_or_duplicate_evaluation_samples_are_not_silently_skipped():
    manifest = TruthManifest.model_validate(
        {
            "dataset": "x",
            "samples": [
                {
                    "filename": "one.png",
                    "template_id": "card",
                    "condition": "scan",
                    "fields": {"id": "1"},
                }
            ],
        }
    )
    result = DocumentResult(document_id="1", source=Source(filename="one.png", page_number=1))
    with pytest.raises(DocumentError):
        evaluate(manifest, [])
    with pytest.raises(DocumentError):
        evaluate(manifest, [result, result])
