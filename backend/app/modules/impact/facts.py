"""Strict validation of self-declared applicant facts.

Only facts in the controlled rule vocabulary are accepted. Values are typed,
bounded and shallow: no nested objects, no long free text, no identity fields.
Nothing here derives a fact from another fact; a missing value stays missing.
"""

from __future__ import annotations

import math
from datetime import date
from typing import Any

from app.core.errors import RegistryError
from app.modules.rules.vocabulary import FACTS, FactSpec

FACTS_SCHEMA_VERSION = "impact-facts-v1"
_MAX_TEXT_INPUT = 64
_MAX_ENUM_VALUES = 20
_NUMERIC_TYPES = frozenset({"amount_inr", "integer", "decimal", "age_years", "duration_days"})


def _reject(code: str, detail: str) -> None:
    raise RegistryError(422, code, detail)


def _validate_string(value: Any, spec: FactSpec) -> None:
    if not isinstance(value, str) or not value.strip():
        _reject("invalid_fact_value", f"{spec.key} must be a non-empty string.")
    if len(value) > _MAX_TEXT_INPUT:
        _reject(
            "invalid_fact_value",
            f"{spec.key} must be at most {_MAX_TEXT_INPUT} characters.",
        )
    if "\n" in value or "\r" in value:
        _reject("invalid_fact_value", f"{spec.key} must not contain line breaks.")


def _validate_enum(value: Any, spec: FactSpec) -> None:
    allowed = set(spec.allowed_values or ())
    values = value if isinstance(value, list) else [value]
    if isinstance(value, list):
        if len(value) > _MAX_ENUM_VALUES:
            _reject("invalid_fact_value", f"{spec.key} lists too many values.")
        if not value:
            _reject("invalid_fact_value", f"{spec.key} must not be an empty list.")
    for item in values:
        if not isinstance(item, str) or item not in allowed:
            _reject(
                "invalid_fact_value",
                f"{spec.key} must be one of {sorted(allowed)}.",
            )


def _validate_date(value: Any, spec: FactSpec) -> None:
    if isinstance(value, date):
        return
    if not isinstance(value, str):
        _reject("invalid_fact_value", f"{spec.key} must be an ISO date (YYYY-MM-DD).")
    try:
        date.fromisoformat(value[:10])
    except ValueError:
        _reject("invalid_fact_value", f"{spec.key} must be an ISO date (YYYY-MM-DD).")


def validate_facts(facts: Any) -> dict[str, Any]:
    """Return a normalised copy of declared facts or raise a 422 domain error."""
    if not isinstance(facts, dict) or not facts:
        _reject("facts_required", "Declare at least one applicant fact.")

    normalised: dict[str, Any] = {}
    for key, value in facts.items():
        if not isinstance(key, str):
            _reject("fact_not_in_vocabulary", "Fact keys must be strings.")
        spec = FACTS.get(key)
        if spec is None:
            _reject(
                "fact_not_in_vocabulary",
                f"{key} is not a recognised applicant fact.",
            )
        if value is None:
            continue
        if isinstance(value, dict):
            _reject("invalid_fact_value", f"{spec.key} must be a scalar value, not an object.")
        if isinstance(value, bool):
            if spec.value_type != "boolean":
                _reject("invalid_fact_value", f"{spec.key} is not a boolean fact.")
            normalised[key] = value
            continue
        if spec.value_type in _NUMERIC_TYPES:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                _reject("invalid_fact_value", f"{spec.key} must be a number.")
            if not math.isfinite(float(value)) or float(value) < 0:
                _reject("invalid_fact_value", f"{spec.key} must be a finite non-negative number.")
            normalised[key] = value
            continue
        if spec.value_type == "enum_set":
            _validate_enum(value, spec)
            normalised[key] = value
            continue
        if spec.value_type == "date":
            _validate_date(value, spec)
            normalised[key] = value if isinstance(value, str) else value.isoformat()
            continue
        if spec.value_type == "free_text":
            _validate_string(value, spec)
            normalised[key] = value
            continue
        _reject("invalid_fact_value", f"{spec.key} has an unsupported value type.")
    return normalised
