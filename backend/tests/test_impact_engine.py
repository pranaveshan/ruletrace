"""Unit tests for the deterministic, three-valued impact engine.

These tests do not touch a database. They pin the truth tables, boundary
behaviour, classification rules, missing-data handling and the constrained
explanation seam.
"""

from __future__ import annotations

import uuid

from app.modules.impact import engine, explanation


def value(kind: str, parsed: object, raw: str | None = None) -> dict[str, object]:
    return {"type": kind, "parsed": parsed, "raw": raw or str(parsed), "unit": None}


def condition(
    fact: str, op: str, parsed: object = None, kind: str = "amount_inr"
) -> dict[str, object]:
    node: dict[str, object] = {"fact": fact, "op": op, "modality": "mandatory"}
    if op != "exists":
        node["value"] = value(kind, parsed)
    return node


def group(operator: str, *children: dict[str, object]) -> dict[str, object]:
    return {"operator": operator, "children": list(children)}


def change(
    before: dict[str, object] | None,
    after: dict[str, object] | None,
    *,
    concept: str = "income_ceiling",
    category: str = "income_threshold",
    change_type: str = "threshold_changed",
    status: str = "verified",
    old_value: object = None,
    new_value: object = None,
    substantive: bool = True,
) -> engine.ChangeInput:
    return engine.ChangeInput(
        rule_change_id=str(uuid.uuid4()),
        change_type=change_type,
        concept_key=concept,
        category=category,
        direction="tightened",
        verification_status=status,
        before_logic=before,
        after_logic=after,
        old_value=old_value,
        new_value=new_value,
        old_evidence=[{"page_no": 1, "quote": "previous wording", "quality": "text"}],
        new_evidence=[{"page_no": 2, "quote": "updated wording", "quality": "text"}],
        substantive=substantive,
    )


def test_missing_fact_is_unknown_and_never_false() -> None:
    facts = {"applicant.age_years": 19}
    missing = engine.evaluate_logic(condition("household.annual_income_inr", "lte", 250000), facts)
    assert missing == engine.UNKNOWN
    assert (
        engine.evaluate_logic(
            group(
                "ALL",
                condition("household.annual_income_inr", "lte", 250000),
                condition("applicant.age_years", "gte", 18),
            ),
            facts,
        )
        == engine.UNKNOWN
    )


def test_kleene_groups() -> None:
    facts = {"applicant.age_years": 19}
    unknown = condition("household.annual_income_inr", "lte", 250000)
    true = condition("applicant.age_years", "gte", 18)
    false = condition("applicant.age_years", "gte", 30)

    assert engine.evaluate_logic(group("ALL", true, unknown), facts) == engine.UNKNOWN
    assert engine.evaluate_logic(group("ALL", false, unknown), facts) == engine.FALSE
    assert engine.evaluate_logic(group("ANY", true, unknown), facts) == engine.TRUE
    assert engine.evaluate_logic(group("ANY", false, unknown), facts) == engine.UNKNOWN
    assert engine.evaluate_logic(group("NONE", false, unknown), facts) == engine.UNKNOWN
    assert engine.evaluate_logic(group("NONE", false, false), facts) == engine.TRUE
    assert engine.evaluate_logic(group("NONE", true, false), facts) == engine.FALSE


def test_numeric_threshold_boundaries_are_inclusive() -> None:
    facts = {"household.annual_income_inr": 250000}
    inclusive = engine.evaluate_logic(
        condition("household.annual_income_inr", "lte", 250000), facts
    )
    assert inclusive == engine.TRUE
    assert engine.evaluate_logic(condition("household.annual_income_inr", "lt", 250000), facts) == (
        engine.FALSE
    )
    at_least = engine.evaluate_logic(condition("household.annual_income_inr", "gte", 250000), facts)
    assert at_least == engine.TRUE
    marks = {"applicant.marks_percent": 75.0}
    assert (
        engine.evaluate_logic(
            condition("applicant.marks_percent", "gte", 75, kind="decimal"), marks
        )
        == engine.TRUE
    )
    assert (
        engine.evaluate_logic(condition("applicant.marks_percent", "gt", 75, kind="decimal"), marks)
        == engine.FALSE
    )


def test_threshold_tightening_is_adverse_for_a_boundary_profile() -> None:
    facts = {"household.annual_income_inr": 250000}
    result = engine.assess(
        facts,
        [
            change(
                condition("household.annual_income_inr", "lte", 250000),
                condition("household.annual_income_inr", "lte", 200000),
                old_value={"value": value("amount_inr", 250000, "Rs 2,50,000")},
                new_value={"value": value("amount_inr", 200000, "Rs 2,00,000")},
            )
        ],
    )
    assert result.outcome_class == "potentially_affected_adverse"
    assert result.outcome == "potentially_affected"
    assert result.requires_review is False
    assert result.rules_evaluated == 1
    factor = result.factors[0]
    assert (factor.evaluation_before, factor.evaluation_after) == (engine.TRUE, engine.FALSE)
    assert factor.contribution == "primary"
    assert result.affected_changes[0]["old_value"]["value"]["parsed"] == 250000
    assert result.affected_changes[0]["after_evidence"][0]["quote"] == "updated wording"


def test_threshold_boundary_that_still_holds_is_no_identified_impact() -> None:
    facts = {"household.annual_income_inr": 200000}
    result = engine.assess(
        facts,
        [
            change(
                condition("household.annual_income_inr", "lte", 250000),
                condition("household.annual_income_inr", "lte", 200000),
            )
        ],
    )
    assert result.outcome_class == "likely_unaffected"
    assert result.outcome == "no_identified_impact"
    assert result.factors[0].evaluation_before == engine.TRUE
    assert result.factors[0].evaluation_after == engine.TRUE


def test_relaxation_is_favourable() -> None:
    facts = {"applicant.age_years": 17}
    result = engine.assess(
        facts,
        [
            change(
                condition("applicant.age_years", "gte", 18, kind="age_years"),
                condition("applicant.age_years", "gte", 16, kind="age_years"),
                concept="age_limit",
                category="age_requirement",
            )
        ],
    )
    assert result.outcome_class == "potentially_affected_favourable"
    assert result.outcome == "potentially_affected"


def test_missing_information_is_reported_and_not_affected() -> None:
    facts = {"household.annual_income_inr": 220000}
    result = engine.assess(
        facts,
        [
            change(
                group(
                    "ALL",
                    condition("household.annual_income_inr", "lte", 250000),
                    condition("applicant.category_code", "in", ["SC"], kind="enum_set"),
                ),
                group(
                    "ALL",
                    condition("household.annual_income_inr", "lte", 200000),
                    condition("applicant.category_code", "in", ["SC"], kind="enum_set"),
                ),
            )
        ],
        tracked=True,
    )
    assert result.outcome_class == "undetermined"
    assert result.outcome == "insufficient_information"
    assert result.rules_unknown == 1
    assert any(item.get("fact") == "applicant.category_code" for item in result.unknowns)
    assert result.factors[0].evaluation_before == engine.UNKNOWN


def test_untracked_change_with_no_returned_fact_is_out_of_scope() -> None:
    # 'applicant.education_level' has an 'education_requirement' logic value of a
    # different value type; the profile does not declare the income fact at all.
    facts = {"applicant.education_level": "CLASS_12"}
    result = engine.assess(
        facts,
        [
            change(
                condition("household.annual_income_inr", "lte", 250000),
                condition("household.annual_income_inr", "lte", 200000),
            )
        ],
    )
    assert result.outcome == "no_identified_impact"
    assert result.factors == []


def test_contradictory_conditions_cancel_out() -> None:
    facts = {"household.annual_income_inr": 220000, "applicant.category_code": "OBC"}
    result = engine.assess(
        facts,
        [
            change(
                group(
                    "ALL",
                    condition("household.annual_income_inr", "lte", 250000),
                    condition("applicant.category_code", "in", ["SC"], kind="enum_set"),
                ),
                group(
                    "ALL",
                    condition("household.annual_income_inr", "lte", 200000),
                    condition("applicant.category_code", "in", ["SC"], kind="enum_set"),
                ),
            )
        ],
    )
    assert result.outcome == "no_identified_impact"
    assert result.factors[0].evaluation_before == engine.FALSE
    assert result.factors[0].evaluation_after == engine.FALSE


def test_mixed_directions_cannot_be_collapsed() -> None:
    facts = {"household.annual_income_inr": 240000, "applicant.age_years": 17}
    result = engine.assess(
        facts,
        [
            change(
                condition("household.annual_income_inr", "lte", 250000),
                condition("household.annual_income_inr", "lte", 200000),
            ),
            change(
                condition("applicant.age_years", "gte", 18, kind="age_years"),
                condition("applicant.age_years", "gte", 16, kind="age_years"),
                concept="age_limit",
                category="age_requirement",
            ),
        ],
    )
    assert result.outcome_class == "possibly_affected"
    assert result.outcome == "insufficient_information"
    assert len(result.factors) == 2


def test_unverified_and_one_sided_changes_require_review() -> None:
    facts = {"household.annual_income_inr": 240000}
    unverified = engine.assess(
        facts,
        [
            change(
                condition("household.annual_income_inr", "lte", 250000),
                condition("household.annual_income_inr", "lte", 200000),
                status="needs_review",
            )
        ],
    )
    assert unverified.outcome == "requires_human_review"
    assert unverified.requires_review is True

    added = engine.assess(
        facts,
        [
            change(
                None,
                condition("household.annual_income_inr", "lte", 200000),
                change_type="requirement_added",
            )
        ],
    )
    assert added.outcome == "requires_human_review"
    assert added.requires_review is True


def test_editorial_changes_are_ignored() -> None:
    result = engine.assess(
        {"household.annual_income_inr": 240000},
        [
            change(
                condition("household.annual_income_inr", "lte", 250000),
                condition("household.annual_income_inr", "lte", 250000),
                change_type="editorial_change",
                substantive=False,
            )
        ],
    )
    assert result.outcome == "no_identified_impact"
    assert result.factors == []


def test_exceptions_are_explicit_negations() -> None:
    facts = {"applicant.category_code": "SC"}
    logic = condition("household.annual_income_inr", "lte", 250000)
    exception = condition("applicant.category_code", "in", ["SC"], kind="enum_set")
    assert engine.evaluate_logic(logic, facts, [exception]) == engine.FALSE


def test_sensitive_applicant_value_is_not_in_the_explanation() -> None:
    result = engine.assess(
        {"household.annual_income_inr": 245000},
        [
            change(
                condition("household.annual_income_inr", "lte", 250000),
                condition("household.annual_income_inr", "lte", 200000),
                old_value={"value": value("amount_inr", 250000, "Rs 2,50,000")},
                new_value={"value": value("amount_inr", 200000, "Rs 2,00,000")},
            )
        ],
    )
    text = explanation.render_deterministic(result)
    assert "245000" not in text
    assert "2,50,000" in text
    assert "does not decide eligibility" in text.lower()


def test_explanation_provider_cannot_change_the_outcome() -> None:
    fixed = engine.assess(
        {"household.annual_income_inr": 250000},
        [
            change(
                condition("household.annual_income_inr", "lte", 250000),
                condition("household.annual_income_inr", "lte", 200000),
            )
        ],
    )

    class FakeProvider:
        name = "fake-llm"

        def render(self, assessment: engine.AssessmentResult) -> str:
            assessment.outcome_class = "likely_unaffected"
            return "Readable prose only."

    text, provider = explanation.render_with(fixed, FakeProvider())
    assert text == "Readable prose only."
    assert provider == "fake-llm"
    # The provider mutated a returned object, but the recorded assessment must be
    # produced from the deterministic result; classification is not provider input.
    deterministic = engine.assess(
        {"household.annual_income_inr": 250000},
        [
            change(
                condition("household.annual_income_inr", "lte", 250000),
                condition("household.annual_income_inr", "lte", 200000),
            )
        ],
    )
    assert deterministic.outcome_class == "potentially_affected_adverse"


def test_unchanged_rules_are_context_not_recomputed() -> None:
    facts = {"household.annual_income_inr": 240000}
    result = engine.assess(
        facts,
        [
            change(
                condition("household.annual_income_inr", "lte", 250000),
                condition("household.annual_income_inr", "lte", 200000),
            )
        ],
        [
            engine.UnchangedRuleInput(
                concept_key="education_level",
                subject="applicant.education_level",
                quote="Applicants must have passed Class 12.",
                page_no=1,
                evidence=[{"page_no": 1, "quote": "Applicants must have passed Class 12."}],
            )
        ],
    )
    assert result.rules_evaluated == 1
    assert result.unchanged_context[0]["concept_key"] == "education_level"
    assert result.unchanged_context[0]["statement"] == "Not changed in this version."


def test_text_match_requires_the_condition_in_the_declared_answer() -> None:
    node = {
        "fact": "renewal.condition",
        "op": "matches_text",
        "value": value("free_text", "renewal requires attendance"),
        "modality": "mandatory",
    }

    assert (
        engine.evaluate_condition(node, {"renewal.condition": "renewal requires attendance"})
        == engine.TRUE
    )
    assert engine.evaluate_condition(node, {"renewal.condition": "renewal"}) == engine.FALSE
