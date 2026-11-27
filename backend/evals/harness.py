"""Run the synthetic rule-extraction evaluation dataset.

The harness exercises the same extractor and validator as production code and
reports observed results. It is deliberately offline and makes no model calls.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.modules.rules.extractor import PageText, extract_candidates
from app.modules.rules.validation import (
    RuleValidationError,
    parse_expression,
    validate_expression,
)

DATASET = Path(__file__).with_name("rule_extraction_v1.json")


@dataclass(frozen=True)
class Prediction:
    category: str
    op: str
    fact: str
    page_no: int
    verification_status: str
    value: dict[str, Any] | None
    range: dict[str, Any] | None
    quote: str
    confidence: float
    flags: tuple[str, ...]
    validation_errors: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "op": self.op,
            "fact": self.fact,
            "page_no": self.page_no,
            "verification_status": self.verification_status,
            "value": self.value,
            "range": self.range,
            "quote": self.quote,
            "confidence": self.confidence,
            "flags": list(self.flags),
            "validation_errors": list(self.validation_errors),
        }


def predict(pages: list[str], threshold: float = 0.85) -> list[Prediction]:
    proposals = extract_candidates(
        [PageText(page_no=index + 1, text=text) for index, text in enumerate(pages)]
    )
    predictions: list[Prediction] = []
    for proposal in proposals:
        errors: tuple[str, ...] = ()
        try:
            expression = parse_expression(proposal.logic_payload())
            errors = tuple(
                validate_expression(expression, [proposal.quote], list(proposal.ambiguity_flags))
            )
        except RuleValidationError as exc:
            errors = tuple(exc.errors)
        status = (
            "needs_review"
            if proposal.ambiguity_flags or proposal.confidence < threshold
            else "candidate"
        )
        predictions.append(
            Prediction(
                category=proposal.category,
                op=proposal.op,
                fact=proposal.fact,
                page_no=proposal.page_no,
                verification_status=status,
                value=proposal.value,
                range=proposal.range,
                quote=proposal.quote,
                confidence=proposal.confidence,
                flags=proposal.ambiguity_flags,
                validation_errors=errors,
            )
        )
    return predictions


def _matches(expected: dict[str, Any], actual: Prediction) -> bool:
    if actual.validation_errors:
        return False
    for key in ("category", "op", "fact", "page_no", "verification_status"):
        if key in expected and expected[key] != getattr(actual, key):
            return False
    if "value" in expected:
        expected_value = expected["value"]
        if expected_value is None:
            if actual.value is not None and actual.value.get("parsed") is not None:
                return False
        elif actual.value is None:
            return False
        else:
            if (
                "parsed" in expected_value
                and actual.value.get("parsed") != expected_value["parsed"]
            ):
                return False
            if "raw" in expected_value and actual.value.get("raw") != expected_value["raw"]:
                return False
    if "range" in expected:
        if actual.range is None:
            return False
        expected_range = expected["range"]
        for side in ("lower", "upper"):
            if side in expected_range:
                actual_value = actual.range.get(side, {}).get("parsed")
                if actual_value != expected_range[side]:
                    return False
    return True


def evaluate_case(case: dict[str, Any], threshold: float = 0.85) -> list[str]:
    predictions = predict(case["pages"], threshold)
    expected = case.get("expect", {}).get("candidates", [])
    failures: list[str] = []
    if len(predictions) != len(expected):
        failures.append(
            f"expected {len(expected)} candidate(s), observed {len(predictions)}: "
            f"{[p.category for p in predictions]}"
        )
    remaining = list(predictions)
    for item in expected:
        matched = next((prediction for prediction in remaining if _matches(item, prediction)), None)
        if matched is None:
            failures.append(f"no prediction matched {item}")
        else:
            remaining.remove(matched)
    return failures


def evaluate(dataset: Path = DATASET, threshold: float = 0.85) -> dict[str, Any]:
    payload = json.loads(dataset.read_text(encoding="utf-8"))
    if payload.get("label") != "synthetic":
        raise ValueError("the evaluation dataset must be labelled synthetic")
    results = []
    for case in payload["cases"]:
        failures = evaluate_case(case, threshold)
        results.append(
            {
                "id": case["id"],
                "passed": not failures,
                "failures": failures,
                "predictions": [
                    prediction.as_dict() for prediction in predict(case["pages"], threshold)
                ],
            }
        )
    passed = sum(1 for item in results if item["passed"])
    return {
        "dataset": dataset.name,
        "synthetic": True,
        "cases": len(results),
        "passed": passed,
        "failed": len(results) - passed,
        "results": results,
    }
