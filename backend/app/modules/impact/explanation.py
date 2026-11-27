"""Readable explanation generation for a completed impact assessment.

The classification is already final before this module is called. An optional
provider (for example a language model) receives only the validated structured
assessment and may rewrite the prose; it cannot change the outcome, the values,
the evidence or the unknowns. The default renderer is deterministic and calls no
external service.
"""

from __future__ import annotations

from typing import Any, Protocol

PROHIBITED_CLAIMS = (
    "you are eligible",
    "you qualify",
    "you will be approved",
    "guaranteed approval",
    "approval is guaranteed",
)


class ExplanationProvider(Protocol):
    """A prose renderer constrained to validated assessment data."""

    name: str

    def render(self, assessment: Any) -> str: ...


def _evidence_line(evidence: list[dict[str, Any]]) -> str | None:
    if not evidence:
        return None
    first = evidence[0]
    quote = first.get("quote")
    page = first.get("page_no")
    if isinstance(quote, str) and quote.strip():
        suffix = f" (page {page})" if page is not None else ""
        return f'"{quote.strip()}"{suffix}'
    return None


def render_deterministic(assessment: Any) -> str:
    """Turn a completed assessment into a short, readable explanation."""
    lines = [assessment.outcome_label, "", assessment.outcome_reason]

    if assessment.affected_changes:
        lines.append("")
        lines.append("Changed conditions that relate to the declared information:")
        for change in assessment.affected_changes:
            lines.append(f"- {change['why']}")
            before = _evidence_line(change.get("before_evidence") or [])
            after = _evidence_line(change.get("after_evidence") or [])
            if before:
                lines.append(f"  Previous wording: {before}")
            if after:
                lines.append(f"  Updated wording: {after}")

    if assessment.unchanged_context:
        lines.append("")
        lines.append("Related conditions that did not change:")
        for item in assessment.unchanged_context:
            label = item["concept_key"].replace("_", " ").capitalize()
            lines.append(f"- {label}: {item['statement']}")

    if assessment.unknowns:
        lines.append("")
        lines.append("Information that is missing or needs official confirmation:")
        for item in assessment.unknowns:
            label = item.get("fact") or item.get("item") or "unknown item"
            lines.append(f"- {label}: {item['why_it_matters']}")

    lines.append("")
    lines.append(assessment.scope_note)
    lines.append("")
    lines.append(assessment.disclaimer["text"])
    return "\n".join(lines)


class DeterministicExplanationProvider:
    name = "deterministic_template"

    def render(self, assessment: Any) -> str:
        return render_deterministic(assessment)


def render_with(assessment: Any, provider: ExplanationProvider | None = None) -> tuple[str, str]:
    """Return ``(text, provider_name)``.

    A malformed or empty provider response falls back to the deterministic text;
    the provider can never alter the classification.
    """
    if provider is None:
        return render_deterministic(assessment), "deterministic_template"
    try:
        text = provider.render(assessment)
    except Exception:
        return render_deterministic(assessment), "deterministic_template"
    if not isinstance(text, str) or not text.strip():
        return render_deterministic(assessment), "deterministic_template"
    return text.strip(), getattr(provider, "name", provider.__class__.__name__)
