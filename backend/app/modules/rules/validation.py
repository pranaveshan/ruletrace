"""Rule AST validation.

The validator is the last line of defence against fabricated values. It rejects a
value whose ``raw`` text is not an exact substring of the evidence quote, a type or
operator the controlled vocabulary does not allow, and any numeric/date value that
cannot be interpreted from the quoted text.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from typing import Any

from pydantic import TypeAdapter, ValidationError

from app.modules.rules.schemas import ComparisonNode, GroupNode, Node, RuleValue
from app.modules.rules.values import AMOUNT_RE, education_codes, find_date, parse_amount
from app.modules.rules.vocabulary import OPERATORS, Modality, fact_spec

_ADAPTER: TypeAdapter[Node] = TypeAdapter(Node)

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ENUM_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 &()./_-]{0,80}$")
MAX_TEXT = 1000


class RuleValidationError(Exception):
    """A schema/value failure safe to return to a reviewer (no page text)."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


def parse_expression(payload: Any) -> Node:
    try:
        return _ADAPTER.validate_python(payload)
    except ValidationError as exc:
        messages = []
        for item in exc.errors()[:10]:
            location = ".".join(str(part) for part in item.get("loc", ()))
            messages.append(f"{location}: {item.get('msg', 'invalid')}")
        raise RuleValidationError(messages) from exc


def validate_expression(
    expression: Node,
    evidence_quotes: list[str],
    ambiguity_flags: list[str],
) -> list[str]:
    errors: list[str] = []
    _walk(expression, evidence_quotes, set(ambiguity_flags), errors, "logic")
    return errors


def _walk(
    node: Node,
    quotes: list[str],
    flags: set[str],
    errors: list[str],
    path: str,
) -> None:
    if isinstance(node, GroupNode):
        if node.operator in {"ALL", "ANY", "NONE"} and len(node.children) < 2:
            errors.append(f"{path}: groups require at least two conditions")
        for index, child in enumerate(node.children):
            _walk(child, quotes, flags, errors, f"{path}.children[{index}]")
        return

    assert isinstance(node, ComparisonNode)
    spec = fact_spec(node.fact)
    if spec is None:
        errors.append(f"{path}: fact '{node.fact}' is not in the controlled vocabulary")
        return
    if node.op not in OPERATORS or node.op not in spec.ops:
        errors.append(f"{path}: operator '{node.op}' is not allowed for fact '{node.fact}'")
        return

    if node.op == "exists":
        return

    if node.op == "between":
        assert node.range is not None
        lower_type = node.range.lower.type
        upper_type = node.range.upper.type
        if lower_type != spec.value_type or upper_type != spec.value_type:
            errors.append(f"{path}: range types must match fact type '{spec.value_type}'")
            return
        _validate_value(node.range.lower, spec, quotes, flags, errors, f"{path}.range.lower")
        _validate_value(node.range.upper, spec, quotes, flags, errors, f"{path}.range.upper")
        if not errors:
            low = _comparable(node.range.lower.parsed)
            high = _comparable(node.range.upper.parsed)
            if low is not None and high is not None and low > high:
                errors.append(f"{path}: range lower bound is greater than the upper bound")
        return

    assert node.value is not None
    if node.value.type != spec.value_type:
        errors.append(
            f"{path}: value type '{node.value.type}' does not match fact type '{spec.value_type}'"
        )
        return
    _validate_value(node.value, spec, quotes, flags, errors, path)


def _validate_value(
    value: RuleValue,
    spec: Any,
    quotes: list[str],
    flags: set[str],
    errors: list[str],
    path: str,
) -> None:
    raw = value.raw.strip()
    if not raw:
        errors.append(f"{path}: raw evidence text is required")
        return
    if not any(raw in quote for quote in quotes):
        errors.append(f"{path}: raw value is not an exact substring of the evidence quote")
        return

    parsed = value.parsed
    if parsed is None:
        if "value_unparsed" not in flags:
            errors.append(
                f"{path}: parsed value is missing; flag the rule 'value_unparsed' to keep it "
                "for review instead of guessing"
            )
        return

    value_type = spec.value_type
    if value_type == "amount_inr":
        _numeric(parsed, path, errors, minimum=0, maximum=1_000_000_000_000)
    elif value_type == "integer":
        _numeric(parsed, path, errors, integer=True, minimum=0, maximum=1_000_000)
    elif value_type == "age_years":
        _numeric(parsed, path, errors, integer=True, minimum=0, maximum=120)
    elif value_type == "duration_days":
        _numeric(parsed, path, errors, integer=True, minimum=1, maximum=3650)
    elif value_type == "decimal":
        _numeric(parsed, path, errors, minimum=0, maximum=100)
    elif value_type == "date":
        if not isinstance(parsed, str) or not DATE_RE.match(parsed):
            errors.append(f"{path}: date values must be ISO YYYY-MM-DD")
            return
        try:
            date.fromisoformat(parsed)
        except ValueError:
            errors.append(f"{path}: invalid calendar date")
    elif value_type == "boolean":
        if not isinstance(parsed, bool):
            errors.append(f"{path}: boolean values must be true or false")
    elif value_type == "enum_set":
        if not isinstance(parsed, list) or not parsed:
            errors.append(f"{path}: enum values must be a non-empty list")
            return
        if not all(isinstance(item, str) and ENUM_TOKEN_RE.match(item) for item in parsed):
            errors.append(f"{path}: enum values contain an unsupported token")
            return
        if len(set(parsed)) != len(parsed):
            errors.append(f"{path}: enum values must be unique")
            return
        if spec.allowed_values is not None and not set(parsed).issubset(set(spec.allowed_values)):
            unsupported = sorted(set(parsed) - set(spec.allowed_values))
            errors.append(f"{path}: unsupported enum value(s): {', '.join(unsupported)}")
    elif value_type == "free_text" and (
        not isinstance(parsed, str) or not parsed.strip() or len(parsed) > MAX_TEXT
    ):
        errors.append(f"{path}: free-text values must be 1..{MAX_TEXT} characters")

    if value.unit is not None and len(value.unit) > 40:
        errors.append(f"{path}: unit is too long")
        return
    if not _parsed_supported(value, spec):
        errors.append(f"{path}: parsed value is not supported by the raw evidence text")


def _parsed_supported(value: RuleValue, spec: Any) -> bool:
    """Independently re-derive the interpretation from the quoted raw text."""
    raw = value.raw.strip()
    parsed = value.parsed
    value_type = spec.value_type

    if value_type == "amount_inr":
        match = AMOUNT_RE.search(raw)
        if match is None:
            return False
        return parse_amount(match.group(1), match.group(2)) == parsed
    if value_type == "age_years":
        match = re.search(r"\b(\d{1,3})\b(?:\s*(?:years?|yrs?))?", raw, re.IGNORECASE)
        return match is not None and int(match.group(1)) == parsed
    if value_type == "decimal":
        match = re.search(r"(\d{1,3}(?:\.\d+)?)\s*(?:%|percent|per cent|marks)", raw, re.IGNORECASE)
        return match is not None and float(match.group(1)) == float(parsed)
    if value_type in {"integer", "duration_days"}:
        match = re.search(r"\d+", raw)
        return match is not None and int(match.group(0)) == parsed
    if value_type == "date":
        found = find_date(raw)
        return found is not None and found[1] == parsed
    if value_type == "free_text":
        return isinstance(parsed, str) and parsed.strip() == raw
    if value_type == "enum_set":
        if not isinstance(parsed, list):
            return False
        if spec.key == "applicant.education_level":
            return all(code in education_codes(raw) for code in parsed)
        upper = raw.upper()
        return all(str(code).upper() in upper for code in parsed)
    if value_type == "boolean":
        return isinstance(parsed, bool)
    return True


def _numeric(
    parsed: Any,
    path: str,
    errors: list[str],
    *,
    integer: bool = False,
    minimum: float,
    maximum: float,
) -> None:
    if isinstance(parsed, bool) or not isinstance(parsed, (int, float)):
        errors.append(f"{path}: expected a number")
        return
    if integer and not float(parsed).is_integer():
        errors.append(f"{path}: expected a whole number")
        return
    if parsed < minimum or parsed > maximum:
        errors.append(f"{path}: value is outside the supported range")


def _comparable(parsed: Any) -> Any:
    if isinstance(parsed, str):
        try:
            return date.fromisoformat(parsed)
        except ValueError:
            return parsed
    if isinstance(parsed, (int, float)) and not isinstance(parsed, bool):
        return parsed
    return None


def canonical_json(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def fingerprint(*parts: Any) -> str:
    return hashlib.sha256(canonical_json(parts).encode("utf-8")).hexdigest()


def rule_fingerprint(
    *,
    version_id: str,
    category: str,
    concept_key: str,
    logic: dict[str, Any],
    scope: dict[str, Any],
    modality: Modality | str,
    ambiguity_flags: list[str],
) -> str:
    return fingerprint(
        version_id,
        category,
        concept_key,
        logic,
        scope,
        modality,
        sorted(ambiguity_flags),
    )
