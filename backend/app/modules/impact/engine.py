"""Deterministic, three-valued differential impact assessment.

This module is pure: it receives self-declared applicant facts and already
verified rule-change records and returns a structured assessment. It never reads
a database, never infers a fact, and never produces an eligibility or approval
verdict. A missing fact evaluates to ``unknown`` and is never coerced to false.

Kleene three-valued logic is used for ``ALL``/``ANY``/``NONE`` groups:

* ``ALL`` is false if any child is false, unknown if none is false and one is
  unknown, otherwise true.
* ``ANY`` is true if any child is true, unknown if none is true and one is
  unknown, otherwise false.
* ``NONE`` is the negation of ``ANY``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from app.modules.rules.vocabulary import FACTS, category_spec

TRUE = "true"
FALSE = "false"
UNKNOWN = "unknown"

OUTCOME_CLASSES = (
    "potentially_affected_adverse",
    "potentially_affected_favourable",
    "possibly_affected",
    "likely_unaffected",
    "undetermined",
)
OUTCOMES = (
    "potentially_affected",
    "no_identified_impact",
    "insufficient_information",
    "requires_human_review",
)

METHODOLOGY_VERSION = "impact-v1"
DISCLAIMER = {
    "version": "2026-11-25",
    "text": (
        "RuleTrace explains what the official document says changed and how that may relate to "
        "the information you entered. It does not decide eligibility, rank applicants, or promise "
        "approval. Always confirm with the official notification and the administering department."
    ),
}
SCOPE_NOTE = (
    "This assessment covers this change set only. It does not address other schemes, other "
    "documents, or rules that are not part of this change."
)

_NUMERIC_OPS = frozenset({"eq", "neq", "lt", "lte", "gt", "gte"})

_OUTCOME_LABELS = {
    "potentially_affected_adverse": (
        "A changed condition may work against a profile like this. Check the official "
        "notification before relying on your preparation."
    ),
    "potentially_affected_favourable": (
        "A changed condition may work in favour of a profile like this. Check the official "
        "notification before relying on your preparation."
    ),
    "possibly_affected": (
        "The change may affect a profile like this, but the effect cannot be fully determined "
        "from the declared information."
    ),
    "likely_unaffected": (
        "No changed condition in this change set depends on the information you provided."
    ),
    "undetermined": (
        "The available information is not sufficient to describe a possible effect from this "
        "change."
    ),
}


@dataclass(frozen=True)
class ChangeInput:
    """One verified rule-change record, reduced to what evaluation needs."""

    rule_change_id: str
    change_type: str
    concept_key: str
    category: str
    direction: str
    verification_status: str
    before_logic: dict[str, Any] | None
    after_logic: dict[str, Any] | None
    old_value: Any = None
    new_value: Any = None
    old_evidence: list[dict[str, Any]] = field(default_factory=list)
    new_evidence: list[dict[str, Any]] = field(default_factory=list)
    before_exceptions: list[Any] = field(default_factory=list)
    after_exceptions: list[Any] = field(default_factory=list)
    substantive: bool = True


@dataclass(frozen=True)
class UnchangedRuleInput:
    concept_key: str
    subject: str
    quote: str | None
    page_no: int | None
    evidence: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class FactorResult:
    rule_change_id: str | None
    fact_key: str | None
    evaluation_before: str
    evaluation_after: str
    contribution: str
    detail: str


@dataclass
class AssessmentResult:
    outcome_class: str
    outcome: str
    requires_review: bool
    outcome_label: str
    outcome_reason: str
    affected_changes: list[dict[str, Any]]
    unchanged_context: list[dict[str, Any]]
    unknowns: list[dict[str, Any]]
    factors: list[FactorResult]
    rules_evaluated: int
    rules_unknown: int
    facts_used: list[str]
    official_source_url: str | None
    disclaimer: dict[str, Any]
    next_steps: list[str]
    scope_note: str
    methodology_version: str
    explanation: str = ""
    explanation_provider: str = "deterministic_template"


# --- logic evaluation -----------------------------------------------------


def referenced_facts(logic: dict[str, Any] | None) -> set[str]:
    """Return every fact key a rule tree mentions, including nested groups."""
    if not isinstance(logic, dict):
        return set()
    facts: set[str] = set()
    if isinstance(logic.get("fact"), str):
        facts.add(logic["fact"])
    for child in logic.get("children") or []:
        if isinstance(child, dict):
            facts |= referenced_facts(child)
    return facts


def _and3(states: Iterable[str]) -> str:
    values = list(states)
    if any(state == FALSE for state in values):
        return FALSE
    if any(state == UNKNOWN for state in values):
        return UNKNOWN
    return TRUE


def _or3(states: Iterable[str]) -> str:
    values = list(states)
    if any(state == TRUE for state in values):
        return TRUE
    if any(state == UNKNOWN for state in values):
        return UNKNOWN
    return FALSE


def _not3(state: str) -> str:
    if state == TRUE:
        return FALSE
    if state == FALSE:
        return TRUE
    return UNKNOWN


def _as_number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _as_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _equals(actual: Any, expected: Any) -> bool:
    actual_number = _as_number(actual)
    expected_number = _as_number(expected)
    if actual_number is not None and expected_number is not None:
        return actual_number == expected_number
    actual_date = _as_date(actual)
    expected_date = _as_date(expected)
    if actual_date is not None and expected_date is not None:
        return actual_date == expected_date
    if isinstance(actual, list):
        return expected in actual
    return actual == expected


def _compare_numbers(actual: float, expected: float, op: str) -> str:
    if op == "eq":
        return TRUE if actual == expected else FALSE
    if op == "neq":
        return TRUE if actual != expected else FALSE
    if op == "lt":
        return TRUE if actual < expected else FALSE
    if op == "lte":
        return TRUE if actual <= expected else FALSE
    if op == "gt":
        return TRUE if actual > expected else FALSE
    if op == "gte":
        return TRUE if actual >= expected else FALSE
    return UNKNOWN


def _compare_dates(actual: date, expected: date, op: str) -> str:
    if op == "eq":
        return TRUE if actual == expected else FALSE
    if op == "neq":
        return TRUE if actual != expected else FALSE
    if op in {"lt", "lte", "gt", "gte"}:
        return (
            TRUE
            if _compare_numbers(float(actual.toordinal()), float(expected.toordinal()), op) == TRUE
            else FALSE
        )
    return UNKNOWN


def evaluate_condition(node: dict[str, Any], facts: dict[str, Any]) -> str:
    """Evaluate one comparison with three-valued logic."""
    fact_key = node.get("fact")
    if not isinstance(fact_key, str):
        return UNKNOWN
    if fact_key not in facts or facts[fact_key] is None:
        # Not declared is unknown, never false.
        return UNKNOWN

    actual = facts[fact_key]
    op = node.get("op")
    if op == "exists":
        return TRUE

    if op == "between":
        bounds = node.get("range") or {}
        lower = (bounds.get("lower") or {}).get("parsed")
        upper = (bounds.get("upper") or {}).get("parsed")
        actual_number = _as_number(actual)
        lower_number = _as_number(lower)
        upper_number = _as_number(upper)
        if None not in (actual_number, lower_number, upper_number):
            return (
                TRUE
                if lower_number <= actual_number <= upper_number  # type: ignore[operator]
                else FALSE
            )
        actual_date = _as_date(actual)
        lower_date = _as_date(lower)
        upper_date = _as_date(upper)
        if None not in (actual_date, lower_date, upper_date):
            return (
                TRUE
                if lower_date <= actual_date <= upper_date  # type: ignore[operator]
                else FALSE
            )
        return UNKNOWN

    payload = node.get("value")
    if not isinstance(payload, dict):
        return UNKNOWN
    expected = payload.get("parsed")
    if expected is None:
        return UNKNOWN

    if op in _NUMERIC_OPS:
        actual_number = _as_number(actual)
        expected_number = _as_number(expected)
        if actual_number is not None and expected_number is not None:
            return _compare_numbers(actual_number, expected_number, str(op))
        actual_date = _as_date(actual)
        expected_date = _as_date(expected)
        if actual_date is not None and expected_date is not None:
            return _compare_dates(actual_date, expected_date, str(op))
        if op in {"eq", "neq"}:
            equal = _equals(actual, expected)
            return (TRUE if equal else FALSE) if op == "eq" else (FALSE if equal else TRUE)
        return UNKNOWN

    if op in {"in", "not_in"}:
        options = expected if isinstance(expected, list) else [expected]
        values = actual if isinstance(actual, list) else [actual]
        present = any(value in options for value in values)
        if op == "in":
            return TRUE if present else FALSE
        return FALSE if present else TRUE

    if op == "matches_text":
        if not isinstance(actual, str) or not isinstance(expected, str):
            return UNKNOWN
        needle = expected.strip().lower()
        haystack = actual.strip().lower()
        if not needle:
            return UNKNOWN
        # The condition text must appear in the applicant's declared text. The
        # reverse substring test would match a short declared answer against a
        # much longer requirement and produce a false favourable result.
        return TRUE if needle in haystack else FALSE

    return UNKNOWN


def evaluate_logic(
    logic: dict[str, Any] | None,
    facts: dict[str, Any],
    exceptions: list[Any] | None = None,
) -> str:
    """Evaluate a rule AST, applying exceptions as explicit negations."""
    if not isinstance(logic, dict):
        return UNKNOWN

    if "operator" in logic:
        operator = logic.get("operator")
        children = [child for child in logic.get("children") or [] if isinstance(child, dict)]
        states = [evaluate_logic(child, facts) for child in children]
        if operator == "ALL":
            base = _and3(states)
        elif operator == "ANY":
            base = _or3(states)
        elif operator == "NONE":
            base = _not3(_or3(states))
        else:
            base = UNKNOWN
    elif isinstance(logic.get("fact"), str):
        base = evaluate_condition(logic, facts)
    else:
        base = UNKNOWN

    if not exceptions:
        return base

    exception_states = [
        evaluate_logic(item, facts) for item in exceptions if isinstance(item, dict)
    ]
    if any(state == TRUE for state in exception_states):
        return FALSE
    if base == TRUE and any(state == UNKNOWN for state in exception_states):
        return UNKNOWN
    return base


# --- assessment -----------------------------------------------------------


def _describe_value(value: Any) -> str | None:
    """Render a rule value for text; never renders an applicant fact."""
    if value is None:
        return None
    if isinstance(value, dict):
        payload = value.get("value")
        if isinstance(payload, dict):
            raw = payload.get("raw")
            if isinstance(raw, str) and raw.strip():
                return raw.strip()
            parsed = payload.get("parsed")
            if parsed is not None:
                return str(parsed)
        bounds = value.get("range")
        if isinstance(bounds, dict):
            lower = _describe_value(bounds.get("lower"))
            upper = _describe_value(bounds.get("upper"))
            if lower and upper:
                return f"{lower} to {upper}"
        for key in ("parsed", "raw", "effective_from", "effective_to", "modality", "subject"):
            if key in value and value[key] is not None:
                return str(value[key])
        return None
    return str(value)


def _concept_label(change: ChangeInput) -> str:
    spec = category_spec(change.category)
    if spec is not None:
        return spec.label.lower()
    return change.concept_key.replace("_", " ")


def _why(change: ChangeInput, effect: str) -> str:
    label = _concept_label(change)
    before = _describe_value(change.old_value)
    after = _describe_value(change.new_value)
    if before and after and before != after:
        statement = f"The {label} changed from {before} to {after}."
    elif before and after:
        statement = f"The {label} still reads {after}."
    elif after:
        statement = f"The {label} is now {after}."
    elif before:
        statement = f"The {label} previously read {before} and is no longer present."
    else:
        statement = f"The {label} changed."
    if effect == "adverse":
        return (
            f"{statement} Your declared information met this condition under the previous "
            "wording but does not meet it under the updated wording."
        )
    if effect == "favourable":
        return (
            f"{statement} Your declared information did not meet this condition under the "
            "previous wording but does meet it under the updated wording."
        )
    if effect == "unknown":
        return (
            f"{statement} This condition could not be fully evaluated from the declared "
            "information; a reviewer must confirm how it applies."
        )
    return f"{statement} This condition evaluates the same for the declared information."


def _evidence_summary(evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "page_no": item.get("page_no"),
            "char_start": item.get("char_start"),
            "char_end": item.get("char_end"),
            "quote": item.get("quote"),
            "quality": item.get("quality"),
            "validation_state": item.get("validation_state"),
        }
        for item in evidence
        if isinstance(item, dict)
    ]


def _missing_fact_unknown(fact_key: str) -> dict[str, Any]:
    spec = FACTS.get(fact_key)
    label = spec.label.lower() if spec is not None else fact_key
    return {
        "fact": fact_key,
        "why_it_matters": (
            f"{label.capitalize()} is needed to evaluate a changed condition but was not provided."
        ),
        "state": "missing",
    }


def assess(
    facts: dict[str, Any],
    changes: list[ChangeInput],
    unchanged_rules: list[UnchangedRuleInput] | None = None,
    *,
    tracked: bool = False,
    official_source_url: str | None = None,
    explain: Callable[[AssessmentResult], str] | None = None,
) -> AssessmentResult:
    """Produce a deterministic differential assessment for one change set.

    ``tracked`` is set when the applicant saved this scheme or change set to
    follow. Every substantive change is then relevant, so undeclared facts are
    reported as missing information rather than silently skipped.
    """
    declared = {key: value for key, value in facts.items() if value is not None}
    evaluated = 0
    rules_unknown = 0
    requires_review = False
    adverse: list[tuple[ChangeInput, str]] = []
    favourable: list[tuple[ChangeInput, str]] = []
    unchanged_outcomes: list[tuple[ChangeInput, str]] = []
    unknown_changes: list[tuple[ChangeInput, str]] = []
    factors: list[FactorResult] = []
    affected_changes: list[dict[str, Any]] = []
    unknowns: dict[tuple[str, str], dict[str, Any]] = {}
    facts_used: set[str] = set()

    for change in changes:
        if not change.substantive or change.change_type == "editorial_change":
            continue
        before_facts = referenced_facts(change.before_logic)
        after_facts = referenced_facts(change.after_logic)
        all_facts = before_facts | after_facts
        relevant = all_facts if tracked else all_facts & set(declared)
        if not relevant:
            continue
        facts_used |= relevant
        for fact_key in sorted(all_facts - set(declared)):
            unknowns.setdefault(("fact", fact_key), _missing_fact_unknown(fact_key))

        primary_fact = sorted(relevant)[0]

        if change.verification_status != "verified":
            requires_review = True
            rules_unknown += 1
            unknown_changes.append((change, "unknown"))
            factors.append(
                FactorResult(
                    rule_change_id=change.rule_change_id,
                    fact_key=primary_fact,
                    evaluation_before=UNKNOWN,
                    evaluation_after=UNKNOWN,
                    contribution="unknown_source",
                    detail="This rule change has not been verified by a reviewer.",
                )
            )
            unknowns.setdefault(
                ("change", change.rule_change_id),
                {
                    "item": f"change:{change.rule_change_id}",
                    "why_it_matters": (
                        "This relevant rule change has not been verified by a reviewer, so its "
                        "effect cannot be relied on."
                    ),
                    "state": "needs_official_confirmation",
                },
            )
            affected_changes.append(_change_summary(change, "unknown", "unknown_source"))
            continue

        if change.before_logic is None or change.after_logic is None:
            requires_review = True
            rules_unknown += 1
            unknown_changes.append((change, "unknown"))
            factors.append(
                FactorResult(
                    rule_change_id=change.rule_change_id,
                    fact_key=primary_fact,
                    evaluation_before="not_evaluated",
                    evaluation_after="not_evaluated",
                    contribution="unknown_source",
                    detail=(
                        "Only one version of this condition is available; a reviewer must confirm "
                        "whether the condition was added, removed or changed."
                    ),
                )
            )
            unknowns.setdefault(
                ("change", change.rule_change_id),
                {
                    "item": f"change:{change.rule_change_id}",
                    "why_it_matters": (
                        "This change records one version only, so its effect on a profile cannot "
                        "be evaluated."
                    ),
                    "state": "needs_official_confirmation",
                },
            )
            affected_changes.append(_change_summary(change, "unknown", "unknown_source"))
            continue

        before = evaluate_logic(change.before_logic, declared, change.before_exceptions)
        after = evaluate_logic(change.after_logic, declared, change.after_exceptions)
        evaluated += 1

        if before == TRUE and after == FALSE:
            effect = "adverse"
            adverse.append((change, effect))
            contribution = "primary"
        elif before == FALSE and after == TRUE:
            effect = "favourable"
            favourable.append((change, effect))
            contribution = "primary"
        elif before == TRUE and after == TRUE:
            effect = "unchanged_true"
            unchanged_outcomes.append((change, effect))
            contribution = "contextual"
        elif before == FALSE and after == FALSE:
            effect = "unchanged_false"
            unchanged_outcomes.append((change, effect))
            contribution = "contextual"
        else:
            effect = "unknown"
            rules_unknown += 1
            unknown_changes.append((change, effect))
            contribution = "unknown_source"
            unknowns.setdefault(
                ("change", change.rule_change_id),
                {
                    "item": f"change:{change.rule_change_id}",
                    "why_it_matters": (
                        "A relevant changed condition could not be fully evaluated from the "
                        "declared information."
                    ),
                    "state": "unknown",
                },
            )

        factors.append(
            FactorResult(
                rule_change_id=change.rule_change_id,
                fact_key=primary_fact,
                evaluation_before=before,
                evaluation_after=after,
                contribution=contribution,
                detail=_why(change, effect),
            )
        )
        affected_changes.append(_change_summary(change, effect, contribution))

    if requires_review:
        outcome_class = (
            "possibly_affected" if (adverse or favourable or evaluated) else "undetermined"
        )
        outcome = "requires_human_review"
        outcome_reason = (
            "At least one relevant rule change has not been verified or cannot be evaluated "
            "without reviewer confirmation."
        )
    elif adverse and favourable:
        outcome_class = "possibly_affected"
        outcome = "insufficient_information"
        outcome_reason = (
            "Some changed conditions may work in favour and others may work against a profile "
            "like this; the change cannot be reduced to a single direction."
        )
    elif adverse:
        outcome_class = "potentially_affected_adverse"
        outcome = "potentially_affected"
        outcome_reason = "A changed condition no longer holds for the declared information."
    elif favourable:
        outcome_class = "potentially_affected_favourable"
        outcome = "potentially_affected"
        outcome_reason = "A changed condition now holds for the declared information."
    elif unknown_changes:
        outcome_class = "undetermined"
        outcome = "insufficient_information"
        outcome_reason = (
            "Relevant changed conditions depend on information that was not provided or could "
            "not be evaluated."
        )
    else:
        outcome_class = "likely_unaffected"
        outcome = "no_identified_impact"
        outcome_reason = (
            "No changed condition in this change set depends on the declared information, or "
            "the declared information meets the same conditions before and after."
        )

    next_steps = [
        "Read the official notification linked to this change set.",
        "Contact the administering department to confirm how the change applies to you.",
        "Correct your saved profile if any declared information is out of date.",
    ]
    if requires_review:
        next_steps.insert(
            0, "Wait for a reviewer to verify this change before relying on the assessment."
        )

    result = AssessmentResult(
        outcome_class=outcome_class,
        outcome=outcome,
        requires_review=requires_review,
        outcome_label=_OUTCOME_LABELS[outcome_class],
        outcome_reason=outcome_reason,
        affected_changes=affected_changes,
        unchanged_context=_unchanged_context(unchanged_rules or []),
        unknowns=sorted(unknowns.values(), key=lambda item: item.get("fact") or item.get("item")),
        factors=factors,
        rules_evaluated=evaluated,
        rules_unknown=rules_unknown,
        facts_used=sorted(facts_used),
        official_source_url=official_source_url,
        disclaimer=dict(DISCLAIMER),
        next_steps=next_steps,
        scope_note=SCOPE_NOTE,
        methodology_version=METHODOLOGY_VERSION,
    )
    result.explanation = explain(result) if explain is not None else ""
    return result


def _change_summary(change: ChangeInput, effect: str, contribution: str) -> dict[str, Any]:
    return {
        "rule_change_id": change.rule_change_id,
        "concept_key": change.concept_key,
        "category": change.category,
        "change_type": change.change_type,
        "direction": change.direction,
        "effect": effect,
        "contribution": contribution,
        "why": _why(change, effect),
        "old_value": change.old_value,
        "new_value": change.new_value,
        "before_evidence": _evidence_summary(change.old_evidence),
        "after_evidence": _evidence_summary(change.new_evidence),
    }


def _unchanged_context(rules: list[UnchangedRuleInput]) -> list[dict[str, Any]]:
    context: list[dict[str, Any]] = []
    seen: set[str] = set()
    for rule in rules:
        if rule.concept_key in seen:
            continue
        seen.add(rule.concept_key)
        context.append(
            {
                "concept_key": rule.concept_key,
                "statement": "Not changed in this version.",
                "quote": rule.quote,
                "page_no": rule.page_no,
                "evidence": _evidence_summary(rule.evidence),
            }
        )
        if len(context) >= 5:
            break
    return context
