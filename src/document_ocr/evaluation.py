"""Aggregate-only metrics against a locally stored, private truth manifest."""

import json
import math
from collections import defaultdict
from collections.abc import Iterable, Iterator
from pathlib import Path
from statistics import median
from typing import Any

from pydantic import Field, field_validator

from document_ocr.config import StrictModel
from document_ocr.errors import DocumentError, ErrorCode
from document_ocr.schemas.output import DocumentResult


class TruthSample(StrictModel):
    filename: str = Field(min_length=1, max_length=255)
    page_number: int = Field(default=1, ge=1)
    template_id: str
    condition: str = Field(min_length=1, max_length=80)
    fields: dict[str, str]
    # Human assessment of the produced alignment, not the algorithm's self-score.
    alignment_correct: bool | None = None

    @field_validator("filename")
    @classmethod
    def filename_only(cls, value):
        if Path(value).name != value or "\\" in value or any(ord(c) < 32 for c in value):
            raise ValueError("filename must be a safe basename")
        return value

    @field_validator("fields")
    @classmethod
    def bounded_fields(cls, value):
        if len(value) > 100 or any(len(text) > 4096 for text in value.values()):
            raise ValueError("truth fields exceed supported limits")
        return value


class TruthManifest(StrictModel):
    dataset: str = Field(min_length=1, max_length=200)
    test_conditions: str = Field(default="", max_length=2000)
    samples: list[TruthSample] = Field(min_length=1)


def edit_distance(left: str, right: str) -> int:
    if len(left) < len(right):
        left, right = right, left
    previous = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        current = [i]
        for j, b in enumerate(right, 1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (a != b)))
        previous = current
    return previous[-1]


def _percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    return round(sorted(values)[max(0, math.ceil(len(values) * p) - 1)], 3)


class _Aggregate:
    def __init__(self):
        self.samples = 0
        self.match = 0
        self.field_count = 0
        self.errors = 0
        self.characters = 0
        self.template_correct = 0
        self.alignment_reviewed = 0
        self.alignment_correct = 0
        self.statuses: dict[str, int] = defaultdict(int)
        self.latencies: list[float] = []
        self.stages: dict[str, list[float]] = defaultdict(list)
        self.fields: dict[str, list[int]] = defaultdict(lambda: [0, 0])

    def add(self, sample: TruthSample, result: DocumentResult) -> None:
        self.samples += 1
        self.statuses[result.status] += 1
        self.template_correct += int(
            result.document is not None and result.document.template_id == sample.template_id
        )
        if sample.alignment_correct is not None:
            self.alignment_reviewed += 1
            self.alignment_correct += int(sample.alignment_correct)
        self.latencies.append(result.processing.duration_ms)
        for stage, duration in result.processing.timings_ms.items():
            self.stages[stage].append(duration)
        for name, expected in sample.fields.items():
            actual = (
                result.fields[name].value
                if name in result.fields and result.fields[name].value is not None
                else ""
            )
            correct = int(actual == expected)
            self.match += correct
            self.field_count += 1
            self.fields[name][0] += correct
            self.fields[name][1] += 1
            self.errors += edit_distance(actual, expected)
            self.characters += len(expected)

    def report(self) -> dict[str, Any]:
        def rate(numerator: int, denominator: int) -> float | None:
            return round(numerator / denominator, 4) if denominator else None

        return {
            "samples": self.samples,
            "exact_field_match": {
                "matched": self.match,
                "total": self.field_count,
                "rate": rate(self.match, self.field_count),
            },
            "character_error_rate": {
                "edits": self.errors,
                "reference_characters": self.characters,
                "rate": rate(self.errors, self.characters),
            },
            "field_accuracy": {
                name: {"matched": counts[0], "total": counts[1], "rate": rate(*counts)}
                for name, counts in sorted(self.fields.items())
            },
            "template_accuracy": {
                "correct": self.template_correct,
                "total": self.samples,
                "rate": rate(self.template_correct, self.samples),
            },
            "alignment_success": {
                "correct": self.alignment_correct,
                "human_reviewed": self.alignment_reviewed,
                "rate": rate(self.alignment_correct, self.alignment_reviewed),
            },
            "review_rate": rate(self.statuses["needs_review"], self.samples),
            "failure_rate": rate(self.statuses["failed"], self.samples),
            "status_counts": {
                key: self.statuses[key] for key in ("accepted", "needs_review", "failed")
            },
            "latency_ms": {
                "median": round(median(self.latencies), 3) if self.latencies else None,
                "p95": _percentile(self.latencies, 0.95),
            },
            "stage_latency_ms": {
                stage: {"median": round(median(values), 3), "p95": _percentile(values, 0.95)}
                for stage, values in sorted(self.stages.items())
            },
        }


def evaluate(manifest: TruthManifest, results: Iterable[DocumentResult]) -> dict[str, Any]:
    truth: dict[tuple[str, int], TruthSample] = {}
    for sample in manifest.samples:
        key = (sample.filename, sample.page_number)
        if key in truth:
            raise DocumentError(
                ErrorCode.INVALID_CONFIGURATION, "Truth manifest has duplicate filename/page pairs."
            )
        truth[key] = sample
    overall = _Aggregate()
    groups: dict[tuple[str, str], _Aggregate] = defaultdict(_Aggregate)
    seen: set[tuple[str, int]] = set()
    for result in results:
        key = (result.source.filename, result.source.page_number)
        if key in seen:
            raise DocumentError(
                ErrorCode.INVALID_CONFIGURATION, "Results have duplicate filename/page pairs."
            )
        if key not in truth:
            raise DocumentError(
                ErrorCode.INVALID_CONFIGURATION, "A result has no corresponding truth sample."
            )
        seen.add(key)
        sample = truth[key]
        overall.add(sample, result)
        groups[(sample.template_id, sample.condition)].add(sample, result)
    if len(seen) != len(truth):
        raise DocumentError(
            ErrorCode.INVALID_CONFIGURATION, "Truth manifest contains samples without results."
        )
    return {
        "dataset": manifest.dataset,
        "test_conditions": manifest.test_conditions,
        "overall": overall.report(),
        "by_template_and_condition": [
            {"template_id": template, "condition": condition, "metrics": aggregate.report()}
            for (template, condition), aggregate in sorted(groups.items())
        ],
    }


def read_results(path: Path, format: str) -> Iterator[DocumentResult]:
    with path.open("r", encoding="utf-8") as stream:
        if format == "jsonl":
            for line in stream:
                if not line.strip():
                    continue
                record = json.loads(line)
                if record.get("kind") == "result":
                    yield DocumentResult.model_validate(record["result"])
                elif record.get("kind") != "summary":
                    raise ValueError("invalid JSONL record")
        else:
            payload = json.load(stream)
            for record in payload["results"]:
                yield DocumentResult.model_validate(record)
