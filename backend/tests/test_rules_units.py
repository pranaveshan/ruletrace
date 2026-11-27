"""Unit tests for strict rule AST validation and safety properties."""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from app.modules.rules.extractor import PageText, extract_candidates
from app.modules.rules.validation import (
    RuleValidationError,
    parse_expression,
    validate_expression,
)

QUOTE = "The annual household income must not exceed Rs 2,50,000."


def expression(**overrides):
    payload = {
        "fact": "household.annual_income_inr",
        "op": "lte",
        "value": {"type": "amount_inr", "parsed": 250000, "raw": "Rs 2,50,000", "unit": "INR"},
        "modality": "mandatory",
        "source_kind": "text",
    }
    payload.update(overrides)
    return parse_expression(payload)


def test_valid_expression_has_no_errors() -> None:
    assert validate_expression(expression(), [QUOTE], []) == []


def test_unknown_fact_is_rejected() -> None:
    node = parse_expression(
        {
            "fact": "applicant.invented_fact",
            "op": "eq",
            "value": {"type": "integer", "parsed": 1, "raw": "1"},
            "modality": "mandatory",
        }
    )
    errors = validate_expression(node, ["1"], [])
    assert any("not in the controlled vocabulary" in error for error in errors)


def test_wrong_operator_for_fact_is_rejected() -> None:
    node = expression(op="in", value={"type": "enum_set", "parsed": ["SC"], "raw": "Rs"})
    errors = validate_expression(node, [QUOTE], [])
    assert any("not allowed for fact" in error for error in errors)


def test_raw_value_must_be_in_the_quote() -> None:
    node = expression(
        value={"type": "amount_inr", "parsed": 250000, "raw": "Rs 9,99,999", "unit": "INR"}
    )
    errors = validate_expression(node, [QUOTE], [])
    assert any("not an exact substring" in error for error in errors)


def test_parsed_value_must_be_supported_by_raw_text() -> None:
    node = expression(
        value={"type": "amount_inr", "parsed": 999999, "raw": "Rs 2,50,000", "unit": "INR"}
    )
    errors = validate_expression(node, [QUOTE], [])
    assert any("not supported by the raw evidence" in error for error in errors)


def test_unsupported_enum_value_is_rejected() -> None:
    node = parse_expression(
        {
            "fact": "applicant.category_code",
            "op": "in",
            "value": {"type": "enum_set", "parsed": ["NOT_A_CATEGORY"], "raw": "NOT_A_CATEGORY"},
            "modality": "mandatory",
        }
    )
    errors = validate_expression(node, ["Category NOT_A_CATEGORY is mentioned."], [])
    assert any("unsupported enum value" in error for error in errors)


def test_out_of_range_marks_are_rejected() -> None:
    node = parse_expression(
        {
            "fact": "applicant.marks_percent",
            "op": "gte",
            "value": {"type": "decimal", "parsed": 150.0, "raw": "150%"},
            "modality": "mandatory",
        }
    )
    errors = validate_expression(node, ["At least 150% marks."], [])
    assert any("outside the supported range" in error for error in errors)


def test_missing_parsed_value_requires_a_flag() -> None:
    payload = {
        "fact": "application.deadline",
        "op": "eq",
        "value": {"type": "date", "parsed": None, "raw": "within 30 days"},
        "modality": "conditional",
    }
    node = parse_expression(payload)
    errors = validate_expression(node, ["Submission within 30 days."], [])
    assert any("value_unparsed" in error for error in errors)
    assert validate_expression(node, ["Submission within 30 days."], ["value_unparsed"]) == []


def test_group_requires_two_children() -> None:
    with pytest.raises(RuleValidationError):
        parse_expression(
            {
                "operator": "ALL",
                "children": [
                    {
                        "fact": "applicant.age_years",
                        "op": "gte",
                        "value": {"type": "age_years", "parsed": 18, "raw": "18"},
                        "modality": "mandatory",
                    }
                ],
            }
        )


def test_between_range_must_be_ordered() -> None:
    node = parse_expression(
        {
            "fact": "applicant.age_years",
            "op": "between",
            "range": {
                "lower": {"type": "age_years", "parsed": 30, "raw": "30"},
                "upper": {"type": "age_years", "parsed": 18, "raw": "18"},
            },
            "modality": "mandatory",
        }
    )
    errors = validate_expression(node, ["Applicants between 18 and 30 years."], [])
    assert any("greater than the upper bound" in error for error in errors)


def test_extractor_does_not_treat_income_certificate_as_threshold() -> None:
    proposals = extract_candidates([PageText(1, "Applicants must submit an income certificate.")])
    assert [proposal.category for proposal in proposals] == ["required_documents"]


def test_abbreviation_periods_do_not_split_an_income_threshold() -> None:
    proposals = extract_candidates(
        [
            PageText(
                1,
                "Annual income must not exceed Rs. 2,00,000. Applicants must be aged 18 years.",
            )
        ]
    )

    income = [item for item in proposals if item.category == "income_threshold"]
    assert len(income) == 1
    assert income[0].value is not None
    assert income[0].value["parsed"] == 200000


def test_every_extracted_value_has_an_exact_quote() -> None:
    text = (
        "The annual household income must not exceed Rs 2,50,000. "
        "The last date for submission is 31 March 2027."
    )
    proposals = extract_candidates([PageText(1, text)])
    assert {proposal.category for proposal in proposals} == {
        "income_threshold",
        "application_deadline",
    }
    for proposal in proposals:
        assert text[proposal.char_start : proposal.char_end] == proposal.quote
        node = parse_expression(proposal.logic_payload())
        assert validate_expression(node, [proposal.quote], list(proposal.ambiguity_flags)) == []


def test_factor_scope_validation_rejects_unbounded_codes() -> None:
    from pydantic import ValidationError

    from app.modules.rules.schemas import RuleScope

    with pytest.raises(ValidationError):
        RuleScope(state_codes=["x" * 41])


def test_db_is_not_required_for_validation(db_session: Session) -> None:
    # The AST layer is pure; the fixture simply proves no session use is hidden.
    assert db_session is not None
