"""Evaluation dataset regression test.

The dataset is synthetic; a failure here means extractor/validator behaviour changed.
"""

from __future__ import annotations

import json

from evals.harness import DATASET, evaluate


def test_synthetic_rule_extraction_dataset_passes() -> None:
    summary = evaluate()

    assert summary["synthetic"] is True
    assert summary["cases"] >= 20
    assert summary["failed"] == 0, [result for result in summary["results"] if not result["passed"]]


def test_dataset_is_explicitly_labelled_synthetic() -> None:
    payload = json.loads(DATASET.read_text(encoding="utf-8"))

    assert payload["label"] == "synthetic"
    assert payload["schema"] == "ruletrace.rule-eval.v1"
    assert all(case.get("note") for case in payload["cases"])
