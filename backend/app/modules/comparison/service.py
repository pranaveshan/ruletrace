"""Deterministic comparison of structured rules across two versions.

Alignment uses structured keys first. Text similarity is used only to propose a
candidate pairing when structured keys differ; it never supplies a value. Every
value, operator, date and evidence reference in a change record comes from the
stored rules of the two versions.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import AdminPrincipal
from app.models.comparison import RuleChange, RuleChangeSet
from app.models.document import Document, DocumentVersion
from app.models.rule import Rule, RuleEvidence, RuleExtractionRun
from app.modules.audit.service import record_event
from app.modules.comparison import similarity
from app.modules.comparison.schemas import (
    ChangeReviewRequest,
    RuleChangeRead,
    RuleChangeSetRead,
    RuleChangeSetSummary,
)
from app.modules.notifications.service import notify_change_set_reviewed
from app.modules.rules.errors import RuleError

DOCUMENT_CATEGORY = "required_documents"
DOCUMENT_ADDED = "document_requirement_added"
DOCUMENT_REMOVED = "document_requirement_removed"
DOCUMENT_CHANGED = "document_requirement_changed"

CHANGE_TYPE_BY_CATEGORY = {
    "income_threshold": "threshold_changed",
    "minimum_marks": "threshold_changed",
    "age_requirement": "threshold_changed",
    "benefit_amount": "benefit_amount_changed",
    "application_opening_date": "deadline_changed",
    "application_deadline": "deadline_changed",
    "education_requirement": "education_condition_changed",
    "eligible_courses": "course_changed",
    "eligible_institutions": "institution_changed",
    "category_condition": "category_changed",
    "required_documents": DOCUMENT_CHANGED,
    "renewal_condition": "logic_changed",
}


def _now() -> datetime:
    return datetime.now(UTC)


def _canonical(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _config(settings: Settings) -> dict[str, Any]:
    return {
        "pipeline_version": settings.rule_comparison_pipeline_version,
        "similarity_threshold": settings.rule_alignment_similarity_threshold,
    }


def config_hash(settings: Settings) -> str:
    return _sha(_canonical(_config(settings)))


@dataclass
class RuleWithEvidence:
    rule: Rule
    evidence: list[RuleEvidence] = field(default_factory=list)

    @property
    def quote(self) -> str:
        return self.evidence[0].quote if self.evidence else ""


@dataclass
class Alignment:
    old: RuleWithEvidence | None
    new: RuleWithEvidence | None
    method: str
    confidence: float


@dataclass
class ChangeDraft:
    change_type: str
    dimension: str
    concept_key: str
    category: str
    old_value: Any
    new_value: Any
    direction: str
    direction_basis: str | None
    severity: str
    substantive: bool
    ambiguity_flags: list[str]
    confidence: float
    fact: str | None = None


def get_version_or_404(session: Session, version_id: uuid.UUID) -> DocumentVersion:
    version = session.get(DocumentVersion, version_id)
    if version is None:
        raise RuleError(
            404, "document_version_not_found", "No document version exists with that id."
        )
    return version


def get_change_set_or_404(session: Session, change_set_id: uuid.UUID) -> RuleChangeSet:
    change_set = session.get(RuleChangeSet, change_set_id)
    if change_set is None:
        raise RuleError(404, "change_set_not_found", "No comparison exists with that id.")
    return change_set


def get_change_or_404(session: Session, change_id: uuid.UUID) -> RuleChange:
    change = session.get(RuleChange, change_id)
    if change is None:
        raise RuleError(404, "rule_change_not_found", "No rule change exists with that id.")
    return change


def _latest_rule_run_id(session: Session, version_id: uuid.UUID) -> uuid.UUID | None:
    return session.scalar(
        select(RuleExtractionRun.id)
        .where(
            RuleExtractionRun.version_id == version_id,
            RuleExtractionRun.status.in_(["succeeded", "partial"]),
        )
        .order_by(RuleExtractionRun.created_at.desc())
        .limit(1)
    )


def _rules_for_version(session: Session, version_id: uuid.UUID) -> list[RuleWithEvidence]:
    latest_run_id = _latest_rule_run_id(session, version_id)
    stmt = select(Rule).where(
        Rule.version_id == version_id,
        Rule.verification_status.notin_(["superseded", "rejected"]),
    )
    if latest_run_id is not None:
        stmt = stmt.where(Rule.extraction_run_id == latest_run_id)
    rules = list(session.scalars(stmt.order_by(Rule.created_at, Rule.id)))
    if not rules:
        return []

    evidence_rows = list(
        session.scalars(
            select(RuleEvidence)
            .where(RuleEvidence.rule_id.in_([rule.id for rule in rules]))
            .order_by(RuleEvidence.page_no, RuleEvidence.char_start)
        )
    )
    by_rule: dict[uuid.UUID, list[RuleEvidence]] = {}
    for item in evidence_rows:
        by_rule.setdefault(item.rule_id, []).append(item)
    return [RuleWithEvidence(rule=rule, evidence=by_rule.get(rule.id, [])) for rule in rules]


def _scope_signature(rule: Rule) -> str:
    return _canonical(rule.scope or {})


def _structured_key(item: RuleWithEvidence) -> tuple[str, str, str, str, str]:
    rule = item.rule
    return (
        rule.scheme_key or "",
        rule.category,
        rule.concept_key,
        _scope_signature(rule),
        rule.subject,
    )


def _group_key(item: RuleWithEvidence) -> tuple[str, str, str, str]:
    scheme, category, concept, scope, _subject = _structured_key(item)
    return (scheme, category, concept, scope)


def _conditions(logic: dict[str, Any]) -> list[dict[str, Any]]:
    if "fact" in logic:
        return [logic]
    result: list[dict[str, Any]] = []
    for child in logic.get("children", []):
        if isinstance(child, dict):
            result.extend(_conditions(child))
    return result


def _conditions_by_fact(logic: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {}
    for condition in _conditions(logic):
        result.setdefault(str(condition.get("fact", "")), []).append(condition)
    return result


def _logic_signature(logic: dict[str, Any]) -> str:
    return _canonical(logic)


def _condition_value(condition: dict[str, Any]) -> Any:
    return condition.get("value", condition.get("range"))


def _parsed(value: Any) -> Any:
    if isinstance(value, dict):
        return value.get("parsed")
    return None


def _pair_score(old: RuleWithEvidence, new: RuleWithEvidence) -> float:
    text = similarity.text_similarity(old.quote, new.quote)
    concept = similarity.concept_similarity(old.rule.concept_key, new.rule.concept_key)
    subject = 0.15 if old.rule.subject == new.rule.subject else 0.0
    same_logic = (
        0.25 if _logic_signature(old.rule.logic) == _logic_signature(new.rule.logic) else 0.0
    )
    return round(min(1.0, 0.50 * text + 0.25 * concept + subject + same_logic), 4)


def _align_rules(
    session: Session,
    from_version_id: uuid.UUID,
    to_version_id: uuid.UUID,
    threshold: float,
) -> tuple[list[Alignment], list[RuleWithEvidence], list[RuleWithEvidence]]:
    old_rules = _rules_for_version(session, from_version_id)
    new_rules = _rules_for_version(session, to_version_id)

    used_old: set[uuid.UUID] = set()
    used_new: set[uuid.UUID] = set()
    alignments: list[Alignment] = []

    old_groups: dict[tuple[str, str, str, str], list[RuleWithEvidence]] = {}
    new_groups: dict[tuple[str, str, str, str], list[RuleWithEvidence]] = {}
    for item in old_rules:
        old_groups.setdefault(_group_key(item), []).append(item)
    for item in new_rules:
        new_groups.setdefault(_group_key(item), []).append(item)

    for key in sorted(set(old_groups) & set(new_groups)):
        candidates = []
        for old in old_groups[key]:
            for new in new_groups[key]:
                candidates.append((_pair_score(old, new), old, new))
        candidates.sort(
            key=lambda item: (item[0], str(item[1].rule.id), str(item[2].rule.id)), reverse=True
        )
        for score, old, new in candidates:
            if old.rule.id in used_old or new.rule.id in used_new:
                continue
            # A matching structured key is the alignment basis; values and wording
            # may differ, which is exactly what the comparison records.
            confidence = 1.0 if old.rule.subject == new.rule.subject else max(0.8, score)
            alignments.append(
                Alignment(old=old, new=new, method="structured_key", confidence=confidence)
            )
            used_old.add(old.rule.id)
            used_new.add(new.rule.id)

    # Constrained similarity fallback: candidate pairing only. The values still
    # come from the two structured rules, and the pair is flagged for review.
    remaining_old = [item for item in old_rules if item.rule.id not in used_old]
    remaining_new = [item for item in new_rules if item.rule.id not in used_new]
    candidates = []
    for old in remaining_old:
        for new in remaining_new:
            if old.rule.category != new.rule.category:
                continue
            concept = similarity.concept_similarity(old.rule.concept_key, new.rule.concept_key)
            if old.rule.subject != new.rule.subject and concept < 0.5:
                continue
            score = _pair_score(old, new)
            if score >= threshold:
                candidates.append((score, old, new))
    candidates.sort(
        key=lambda item: (item[0], str(item[1].rule.id), str(item[2].rule.id)), reverse=True
    )
    for score, old, new in candidates:
        if old.rule.id in used_old or new.rule.id in used_new:
            continue
        alignments.append(
            Alignment(old=old, new=new, method="similarity", confidence=round(score, 3))
        )
        used_old.add(old.rule.id)
        used_new.add(new.rule.id)

    unmatched_old = [item for item in old_rules if item.rule.id not in used_old]
    unmatched_new = [item for item in new_rules if item.rule.id not in used_new]
    return alignments, unmatched_old, unmatched_new


def _evidence_payload(evidence: list[RuleEvidence]) -> list[dict[str, Any]]:
    return [
        {
            "evidence_id": str(item.id),
            "page_no": item.page_no,
            "char_start": item.char_start,
            "char_end": item.char_end,
            "quote": item.quote,
            "quote_sha256": item.quote_sha256,
            "quality": item.evidence_quality,
            "validation_state": item.validation_state,
        }
        for item in evidence
    ]


def _snapshot(item: RuleWithEvidence | None) -> dict[str, Any] | None:
    if item is None:
        return None
    rule = item.rule
    return {
        "rule_id": str(rule.id),
        "category": rule.category,
        "concept_key": rule.concept_key,
        "subject": rule.subject,
        "logic": rule.logic,
        "scope": rule.scope,
        "modality": rule.modality,
        "temporal": rule.temporal,
        "exceptions": rule.exceptions,
        "ambiguity_flags": rule.ambiguity_flags,
        "verification_status": rule.verification_status,
        "extraction_confidence": float(rule.extraction_confidence),
    }


def _effective(item: RuleWithEvidence | None) -> tuple[date | None, str]:
    if item is None:
        return None, "unknown"
    raw = (item.rule.temporal or {}).get("effective_from")
    if not raw:
        return None, "unknown"
    try:
        return date.fromisoformat(str(raw)[:10]), "explicit"
    except ValueError:
        return None, "unknown"


def _base_flags(old: RuleWithEvidence, new: RuleWithEvidence, method: str) -> list[str]:
    flags: list[str] = []
    if method == "similarity":
        flags.append("alignment_unconfirmed")
    if old.rule.verification_status != "verified" or new.rule.verification_status != "verified":
        flags.append("extraction_unverified")
    for item in (old, new):
        if "value_unparsed" in (item.rule.ambiguity_flags or []):
            flags.append("value_unparsed")
        if item.rule.modality in {"discretionary", "conditional"}:
            flags.append("discretionary_language")
        if any(evidence.validation_state != "valid" for evidence in item.evidence):
            flags.append("evidence_stale")
    return sorted(set(flags))


def _direction_for_numeric(category: str, old: Any, new: Any) -> tuple[str, str | None]:
    if not isinstance(old, (int, float)) or not isinstance(new, (int, float)):
        return "unknown", None
    if old == new:
        return "neutral", "value_unchanged"
    if category == "income_threshold":
        return (
            ("tightened", "income_ceiling_decreased")
            if new < old
            else ("relaxed", "income_ceiling_increased")
        )
    if category in {"minimum_marks", "age_requirement"}:
        return ("tightened", "minimum_increased") if new > old else ("relaxed", "minimum_decreased")
    if category == "benefit_amount":
        return ("relaxed", "benefit_increased") if new > old else ("tightened", "benefit_decreased")
    return "neutral", "numeric_value_changed"


def _direction_for_deadline(old: Any, new: Any) -> tuple[str, str | None]:
    if not isinstance(old, str) or not isinstance(new, str):
        return "unknown", None
    if new > old:
        return "relaxed", "deadline_extended"
    if new < old:
        return "tightened", "deadline_advanced"
    return "neutral", "deadline_unchanged"


def _severity(change_type: str, substantive: bool) -> str:
    if not substantive:
        return "info"
    if change_type in {
        "threshold_changed",
        "deadline_changed",
        "effective_date_changed",
        "subject_changed",
    }:
        return "high"
    if change_type in {
        "benefit_amount_changed",
        "document_requirement_added",
        "document_requirement_removed",
        "document_requirement_changed",
        "requirement_added",
        "requirement_removed",
        "education_condition_changed",
        "course_changed",
        "category_changed",
        "scope_changed",
        "modality_changed",
    }:
        return "medium"
    return "low"


def _value_change_type(category: str) -> str:
    return CHANGE_TYPE_BY_CATEGORY.get(category, "threshold_changed")


def _node_value(condition: dict[str, Any]) -> dict[str, Any]:
    result = {"fact": condition.get("fact"), "op": condition.get("op")}
    if condition.get("value") is not None:
        result["value"] = condition.get("value")
    if condition.get("range") is not None:
        result["range"] = condition.get("range")
    return result


def _compare_conditions(old: RuleWithEvidence, new: RuleWithEvidence) -> list[ChangeDraft]:
    drafts: list[ChangeDraft] = []
    category = old.rule.category
    old_map = _conditions_by_fact(old.rule.logic)
    new_map = _conditions_by_fact(new.rule.logic)

    for fact in sorted(set(old_map) | set(new_map)):
        old_nodes = old_map.get(fact, [])
        new_nodes = new_map.get(fact, [])
        if not old_nodes or not new_nodes:
            drafts.append(
                ChangeDraft(
                    change_type="logic_changed",
                    dimension="conditions",
                    concept_key=old.rule.concept_key,
                    category=category,
                    old_value=[_node_value(node) for node in old_nodes] or None,
                    new_value=[_node_value(node) for node in new_nodes] or None,
                    direction="unknown",
                    direction_basis="condition_presence",
                    severity="high",
                    substantive=True,
                    ambiguity_flags=["condition_presence"],
                    confidence=0.7,
                    fact=fact,
                )
            )
            continue
        if len(old_nodes) != len(new_nodes):
            drafts.append(
                ChangeDraft(
                    change_type="logic_changed",
                    dimension="conditions",
                    concept_key=old.rule.concept_key,
                    category=category,
                    old_value=[_node_value(node) for node in old_nodes],
                    new_value=[_node_value(node) for node in new_nodes],
                    direction="unknown",
                    direction_basis="condition_count_changed",
                    severity="high",
                    substantive=True,
                    ambiguity_flags=[],
                    confidence=0.8,
                    fact=fact,
                )
            )
            continue

        for old_node, new_node in zip(old_nodes, new_nodes, strict=True):
            old_value = _node_value(old_node)
            new_value = _node_value(new_node)
            old_op = old_node.get("op")
            new_op = new_node.get("op")
            if old_op != new_op:
                drafts.append(
                    ChangeDraft(
                        change_type="operator_changed",
                        dimension="operator",
                        concept_key=old.rule.concept_key,
                        category=category,
                        old_value=old_value,
                        new_value=new_value,
                        direction="unknown",
                        direction_basis="operator_changed",
                        severity="high",
                        substantive=True,
                        ambiguity_flags=["operator_change"],
                        confidence=0.85,
                        fact=fact,
                    )
                )

            old_payload = _condition_value(old_node)
            new_payload = _condition_value(new_node)
            if old_payload is None or new_payload is None:
                if old_payload != new_payload:
                    drafts.append(
                        ChangeDraft(
                            change_type="logic_changed",
                            dimension="value",
                            concept_key=old.rule.concept_key,
                            category=category,
                            old_value=old_value,
                            new_value=new_value,
                            direction="unknown",
                            direction_basis="value_shape_changed",
                            severity="high",
                            substantive=True,
                            ambiguity_flags=["value_shape_changed"],
                            confidence=0.75,
                            fact=fact,
                        )
                    )
                continue

            old_parsed = _parsed(old_payload)
            new_parsed = _parsed(new_payload)
            old_type = old_payload.get("type") if isinstance(old_payload, dict) else None
            new_type = new_payload.get("type") if isinstance(new_payload, dict) else None
            if old_type != new_type:
                drafts.append(
                    ChangeDraft(
                        change_type="unparsed_change",
                        dimension="value_type",
                        concept_key=old.rule.concept_key,
                        category=category,
                        old_value=old_value,
                        new_value=new_value,
                        direction="unknown",
                        direction_basis="value_type_changed",
                        severity="medium",
                        substantive=True,
                        ambiguity_flags=["value_type_changed"],
                        confidence=0.7,
                        fact=fact,
                    )
                )
                continue

            if _canonical(old_parsed) != _canonical(new_parsed):
                if category in {
                    "application_opening_date",
                    "application_deadline",
                }:
                    direction, basis = _direction_for_deadline(old_parsed, new_parsed)
                elif category in {
                    "income_threshold",
                    "minimum_marks",
                    "age_requirement",
                    "benefit_amount",
                }:
                    direction, basis = _direction_for_numeric(category, old_parsed, new_parsed)
                else:
                    direction, basis = "unknown", "value_changed"
                drafts.append(
                    ChangeDraft(
                        change_type=_value_change_type(category),
                        dimension="parsed_value",
                        concept_key=old.rule.concept_key,
                        category=category,
                        old_value=old_value,
                        new_value=new_value,
                        direction=direction,
                        direction_basis=basis,
                        severity=_severity(_value_change_type(category), True),
                        substantive=True,
                        ambiguity_flags=[],
                        confidence=0.95,
                        fact=fact,
                    )
                )
            elif _canonical(old_payload) != _canonical(new_payload):
                drafts.append(
                    ChangeDraft(
                        change_type="editorial_change",
                        dimension="raw_text",
                        concept_key=old.rule.concept_key,
                        category=category,
                        old_value={"raw": old_payload.get("raw")},
                        new_value={"raw": new_payload.get("raw")},
                        direction="neutral",
                        direction_basis="same_parsed_value",
                        severity="info",
                        substantive=False,
                        ambiguity_flags=[],
                        confidence=0.95,
                        fact=fact,
                    )
                )

            if old_node.get("modality") != new_node.get("modality"):
                drafts.append(
                    ChangeDraft(
                        change_type="modality_changed",
                        dimension="node_modality",
                        concept_key=old.rule.concept_key,
                        category=category,
                        old_value={"modality": old_node.get("modality")},
                        new_value={"modality": new_node.get("modality")},
                        direction="unknown",
                        direction_basis="modality_changed",
                        severity="medium",
                        substantive=True,
                        ambiguity_flags=["modality_change"],
                        confidence=0.8,
                        fact=fact,
                    )
                )

    if _logic_signature(old.rule.logic) != _logic_signature(new.rule.logic):
        old_shape = {k: v for k, v in old.rule.logic.items() if k != "children"}
        new_shape = {k: v for k, v in new.rule.logic.items() if k != "children"}
        if old_shape != new_shape and not drafts:
            drafts.append(
                ChangeDraft(
                    change_type="logic_changed",
                    dimension="group_structure",
                    concept_key=old.rule.concept_key,
                    category=category,
                    old_value=old_shape,
                    new_value=new_shape,
                    direction="unknown",
                    direction_basis="group_structure_changed",
                    severity="high",
                    substantive=True,
                    ambiguity_flags=["logic_structure_changed"],
                    confidence=0.7,
                )
            )
    return drafts


def _pair_drafts(
    old: RuleWithEvidence, new: RuleWithEvidence, method: str, pair_confidence: float
) -> list[ChangeDraft]:
    flags = _base_flags(old, new, method)
    rule_factor = min(float(old.rule.extraction_confidence), float(new.rule.extraction_confidence))
    base_confidence = round(min(1.0, pair_confidence * rule_factor), 3)
    drafts: list[ChangeDraft] = []

    if old.rule.subject != new.rule.subject:
        drafts.append(
            ChangeDraft(
                change_type="subject_changed",
                dimension="subject",
                concept_key=old.rule.concept_key,
                category=old.rule.category,
                old_value={"subject": old.rule.subject},
                new_value={"subject": new.rule.subject},
                direction="unknown",
                direction_basis="subject_changed",
                severity="high",
                substantive=True,
                ambiguity_flags=["subject_changed"],
                confidence=base_confidence,
            )
        )

    drafts.extend(_compare_conditions(old, new))

    if old.rule.modality != new.rule.modality:
        drafts.append(
            ChangeDraft(
                change_type="modality_changed",
                dimension="modality",
                concept_key=old.rule.concept_key,
                category=old.rule.category,
                old_value={"modality": old.rule.modality},
                new_value={"modality": new.rule.modality},
                direction="unknown",
                direction_basis="rule_modality_changed",
                severity="medium",
                substantive=True,
                ambiguity_flags=[],
                confidence=base_confidence,
            )
        )

    if _scope_signature(old.rule) != _scope_signature(new.rule):
        drafts.append(
            ChangeDraft(
                change_type="scope_changed",
                dimension="scope",
                concept_key=old.rule.concept_key,
                category=old.rule.category,
                old_value=old.rule.scope,
                new_value=new.rule.scope,
                direction="unknown",
                direction_basis="scope_changed",
                severity="high",
                substantive=True,
                ambiguity_flags=[],
                confidence=base_confidence,
            )
        )

    old_from = (old.rule.temporal or {}).get("effective_from")
    new_from = (new.rule.temporal or {}).get("effective_from")
    if old_from != new_from:
        drafts.append(
            ChangeDraft(
                change_type="effective_date_changed",
                dimension="effective_from",
                concept_key=old.rule.concept_key,
                category=old.rule.category,
                old_value={"effective_from": old_from},
                new_value={"effective_from": new_from},
                direction="unknown",
                direction_basis="effective_date_changed",
                severity="high",
                substantive=True,
                ambiguity_flags=[] if old_from and new_from else ["effective_date_unknown"],
                confidence=base_confidence,
            )
        )

    old_to = (old.rule.temporal or {}).get("effective_to")
    new_to = (new.rule.temporal or {}).get("effective_to")
    if old_to != new_to:
        drafts.append(
            ChangeDraft(
                change_type="effective_date_changed",
                dimension="effective_to",
                concept_key=old.rule.concept_key,
                category=old.rule.category,
                old_value={"effective_to": old_to},
                new_value={"effective_to": new_to},
                direction="unknown",
                direction_basis="effective_end_changed",
                severity="high",
                substantive=True,
                ambiguity_flags=[] if old_to and new_to else ["effective_date_unknown"],
                confidence=base_confidence,
            )
        )

    old_exceptions = _canonical(old.rule.exceptions or [])
    new_exceptions = _canonical(new.rule.exceptions or [])
    if old_exceptions != new_exceptions:
        old_list = old.rule.exceptions or []
        new_list = new.rule.exceptions or []
        change_type = "exception_added"
        if not new_list:
            change_type = "exception_removed"
        elif old_list and new_list:
            change_type = "logic_changed"
        drafts.append(
            ChangeDraft(
                change_type=change_type,
                dimension="exceptions",
                concept_key=old.rule.concept_key,
                category=old.rule.category,
                old_value=old_list,
                new_value=new_list,
                direction="relaxed" if change_type == "exception_added" else "unknown",
                direction_basis=change_type,
                severity="medium",
                substantive=True,
                ambiguity_flags=[],
                confidence=base_confidence,
            )
        )

    if not drafts and old.quote != new.quote:
        drafts.append(
            ChangeDraft(
                change_type="editorial_change",
                dimension="raw_text",
                concept_key=old.rule.concept_key,
                category=old.rule.category,
                old_value={"quote": old.quote},
                new_value={"quote": new.quote},
                direction="neutral",
                direction_basis="same_structured_rule",
                severity="info",
                substantive=False,
                ambiguity_flags=[],
                confidence=base_confidence,
            )
        )

    for draft in drafts:
        draft.ambiguity_flags = sorted(set(draft.ambiguity_flags + flags))
        draft.confidence = min(draft.confidence, base_confidence)
    return drafts


def _added_removed_draft(
    item: RuleWithEvidence, *, added: bool, counterpart_not_extracted: bool = False
) -> ChangeDraft:
    rule = item.rule
    flags = ["presence_not_confirmed" if added else "missing_not_removal"]
    if counterpart_not_extracted:
        # The other version has no extraction run at all, so absence is even
        # weaker evidence than a completed extraction that yielded no rule.
        flags.append("counterpart_not_extracted")
    if rule.verification_status != "verified":
        flags.append("extraction_unverified")
    if rule.modality in {"discretionary", "conditional"}:
        flags.append("discretionary_language")
    change_type = DOCUMENT_ADDED if rule.category == DOCUMENT_CATEGORY else "requirement_added"
    if not added:
        change_type = (
            DOCUMENT_REMOVED if rule.category == DOCUMENT_CATEGORY else "requirement_removed"
        )
    snapshot = _snapshot(item)
    return ChangeDraft(
        change_type=change_type,
        dimension="presence",
        concept_key=rule.concept_key,
        category=rule.category,
        old_value=snapshot if not added else None,
        new_value=snapshot if added else None,
        direction="unknown",
        direction_basis="extraction_presence_not_official_change",
        severity="medium",
        substantive=True,
        ambiguity_flags=sorted(set(flags)),
        confidence=round(0.6 * float(rule.extraction_confidence), 3),
    )


def _change_key(
    draft: ChangeDraft, old: RuleWithEvidence | None, new: RuleWithEvidence | None
) -> str:
    base = "|".join(
        [
            draft.category,
            draft.concept_key,
            draft.change_type,
            draft.dimension,
            draft.fact or "",
            str(old.rule.id) if old else "none",
            str(new.rule.id) if new else "none",
        ]
    )
    if len(base) <= 200:
        return base
    return f"{draft.category}:{draft.change_type}:{_sha(base)[:32]}"


def compare_versions(
    session: Session,
    settings: Settings,
    principal: AdminPrincipal,
    from_version_id: uuid.UUID,
    to_version_id: uuid.UUID,
) -> tuple[RuleChangeSet, bool]:
    if from_version_id == to_version_id:
        raise RuleError(422, "same_version", "Choose two different document versions.")
    from_version = get_version_or_404(session, from_version_id)
    to_version = get_version_or_404(session, to_version_id)
    if from_version.document_id != to_version.document_id:
        raise RuleError(
            422,
            "cross_document_comparison",
            "Versions must belong to the same document family.",
        )
    from_run_id = _latest_rule_run_id(session, from_version_id)
    to_run_id = _latest_rule_run_id(session, to_version_id)
    if from_run_id is None and to_run_id is None:
        raise RuleError(
            409,
            "rules_not_extracted",
            "At least one version needs a completed rule extraction before comparison.",
        )

    digest = config_hash(settings)
    existing = session.scalar(
        select(RuleChangeSet).where(
            RuleChangeSet.from_version_id == from_version_id,
            RuleChangeSet.to_version_id == to_version_id,
            RuleChangeSet.config_hash == digest,
        )
    )
    if existing is not None:
        return existing, False

    alignments, removed, added = _align_rules(
        session,
        from_version_id,
        to_version_id,
        settings.rule_alignment_similarity_threshold,
    )

    change_set = RuleChangeSet(
        document_id=from_version.document_id,
        from_version_id=from_version_id,
        to_version_id=to_version_id,
        scheme_key=None,
        diff_pipeline_version=settings.rule_comparison_pipeline_version,
        config_hash=digest,
        status="draft",
        alignment_method="structured_key",
        counts={},
        has_substantive_change=False,
        requires_review=False,
        blocked_reason=None,
    )
    session.add(change_set)
    session.flush()

    changes: list[RuleChange] = []
    all_alignments: list[tuple[ChangeDraft, Alignment]] = []
    for alignment in alignments:
        assert alignment.old is not None and alignment.new is not None
        drafts = _pair_drafts(alignment.old, alignment.new, alignment.method, alignment.confidence)
        all_alignments.extend((draft, alignment) for draft in drafts)

    for draft, alignment in all_alignments:
        changes.append(
            _build_change(
                change_set,
                draft,
                old=alignment.old,
                new=alignment.new,
            )
        )

    for item in removed:
        changes.append(
            _build_change(
                change_set,
                _added_removed_draft(
                    item, added=False, counterpart_not_extracted=to_run_id is None
                ),
                old=item,
                new=None,
            )
        )
    for item in added:
        changes.append(
            _build_change(
                change_set,
                _added_removed_draft(
                    item, added=True, counterpart_not_extracted=from_run_id is None
                ),
                old=None,
                new=item,
            )
        )

    session.add_all(changes)
    session.flush()

    counts: dict[str, int] = {}
    for change in changes:
        counts[change.change_type] = counts.get(change.change_type, 0) + 1
    has_substantive = any(change.substantive for change in changes)
    requires_review = any(change.verification_status == "needs_review" for change in changes)
    methods = {alignment.method for alignment in alignments}
    if not methods:
        alignment_method = "structured_key"
    elif methods == {"similarity"}:
        alignment_method = "similarity"
    elif "similarity" in methods:
        alignment_method = "mixed"
    else:
        alignment_method = "structured_key"

    blockers: list[str] = []
    if any(
        alignment.old is not None
        and alignment.new is not None
        and (
            alignment.old.rule.verification_status != "verified"
            or alignment.new.rule.verification_status != "verified"
        )
        for alignment in alignments
    ):
        blockers.append("Some compared rules are not verified.")
    if "similarity" in methods:
        blockers.append("Some rule alignments use similarity and need confirmation.")
    if added or removed:
        blockers.append("Added or removed rules need reviewer confirmation.")
    if any("evidence_stale" in change.ambiguity_flags for change in changes):
        blockers.append("Some evidence failed validation.")

    change_set.counts = counts
    change_set.has_substantive_change = has_substantive
    change_set.requires_review = requires_review
    change_set.alignment_method = alignment_method
    change_set.status = "blocked" if blockers else "draft"
    change_set.blocked_reason = " ".join(blockers) if blockers else None
    change_set.scheme_key = _scheme_key(session, from_version)

    record_event(
        session,
        actor_type=principal.actor_type,
        actor_ref=principal.actor_ref,
        action="rules.compared",
        target_type="document",
        target_id=from_version.document_id,
        source_id=None,
        changes={
            "change_set_id": change_set.id,
            "from_version_id": from_version_id,
            "to_version_id": to_version_id,
            "counts": counts,
            "alignment_method": alignment_method,
        },
        reason="Version comparison completed; no rule or change was published.",
    )
    session.commit()
    return change_set, True


def _scheme_key(session: Session, version: DocumentVersion) -> str | None:
    from app.models.scheme import Scheme

    document = session.get(Document, version.document_id)
    if document is None or document.scheme_id is None:
        return None
    return session.scalar(select(Scheme.scheme_key).where(Scheme.id == document.scheme_id))


def _build_change(
    change_set: RuleChangeSet,
    draft: ChangeDraft,
    *,
    old: RuleWithEvidence | None,
    new: RuleWithEvidence | None,
) -> RuleChange:
    effective_item = new or old
    effective_date, effective_status = _effective(effective_item)
    flags = sorted(set(draft.ambiguity_flags))
    verification = "needs_review" if flags else "pending"
    confidence = max(0.0, min(1.0, draft.confidence))
    return RuleChange(
        change_set_id=change_set.id,
        change_key=_change_key(draft, old, new),
        change_type=draft.change_type,
        dimension=draft.dimension,
        concept_key=draft.concept_key,
        category=draft.category,
        before_rule_id=old.rule.id if old else None,
        after_rule_id=new.rule.id if new else None,
        before_snapshot=_snapshot(old),
        after_snapshot=_snapshot(new),
        old_value=draft.old_value,
        new_value=draft.new_value,
        old_evidence=_evidence_payload(old.evidence) if old else [],
        new_evidence=_evidence_payload(new.evidence) if new else [],
        before_quote=old.quote if old else None,
        after_quote=new.quote if new else None,
        before_page_no=old.evidence[0].page_no if old and old.evidence else None,
        after_page_no=new.evidence[0].page_no if new and new.evidence else None,
        effective_date=effective_date,
        effective_date_status=effective_status,
        confidence=Decimal(str(round(confidence, 3))),
        verification_status=verification,
        direction=draft.direction,
        direction_basis=draft.direction_basis,
        severity=draft.severity,
        substantive=draft.substantive,
        ambiguity_flags=flags,
    )


def build_change_set_read(session: Session, change_set: RuleChangeSet) -> RuleChangeSetRead:
    changes = list(
        session.scalars(
            select(RuleChange)
            .where(RuleChange.change_set_id == change_set.id)
            .order_by(RuleChange.created_at, RuleChange.id)
        )
    )
    return RuleChangeSetRead.model_validate(change_set).model_copy(
        update={"changes": [RuleChangeRead.model_validate(item) for item in changes]}
    )


def list_change_sets(
    session: Session,
    *,
    document_id: uuid.UUID | None = None,
    status: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[RuleChangeSet], int]:
    stmt = select(RuleChangeSet)
    count_stmt = select(func.count()).select_from(RuleChangeSet)
    conditions = []
    if document_id is not None:
        conditions.append(RuleChangeSet.document_id == document_id)
    if status is not None:
        conditions.append(RuleChangeSet.status == status)
    for condition in conditions:
        stmt = stmt.where(condition)
        count_stmt = count_stmt.where(condition)
    total = int(session.scalar(count_stmt) or 0)
    items = list(
        session.scalars(stmt.order_by(RuleChangeSet.created_at.desc()).limit(limit).offset(offset))
    )
    return items, total


def review_change(
    session: Session,
    principal: AdminPrincipal,
    change_id: uuid.UUID,
    payload: ChangeReviewRequest,
) -> RuleChange:
    change = get_change_or_404(session, change_id)
    if payload.decision in {"confirm", "correct"}:
        flags = set(change.ambiguity_flags or [])
        if "evidence_stale" in flags:
            raise RuleError(
                409,
                "evidence_stale",
                "Evidence fails validation; re-extract or repair the evidence before confirming.",
            )
        referenced_rule_ids = [
            rule_id
            for rule_id in (change.before_rule_id, change.after_rule_id)
            if rule_id is not None
        ]
        if referenced_rule_ids:
            statuses = dict(
                session.execute(
                    select(Rule.id, Rule.verification_status).where(
                        Rule.id.in_(referenced_rule_ids)
                    )
                ).all()
            )
            if any(statuses.get(rule_id) != "verified" for rule_id in referenced_rule_ids):
                raise RuleError(
                    409,
                    "unverified_rules",
                    "Verify both underlying rules before confirming their comparison.",
                )
    status = "verified" if payload.decision in {"confirm", "correct"} else "rejected"
    change.verification_status = status
    change.review_note = payload.reason
    change.reviewed_at = _now()
    change.reviewed_by_ref = principal.actor_ref
    if payload.direction is not None:
        change.direction = payload.direction
        change.direction_basis = f"reviewer:{payload.decision}"
    if payload.severity is not None:
        change.severity = payload.severity
    session.flush()

    change_set = get_change_set_or_404(session, change.change_set_id)
    remaining = int(
        session.scalar(
            select(func.count())
            .select_from(RuleChange)
            .where(
                RuleChange.change_set_id == change_set.id,
                RuleChange.verification_status.in_(["pending", "needs_review"]),
            )
        )
        or 0
    )
    notified = 0
    if remaining == 0:
        change_set.requires_review = False
        change_set.status = "reviewed"
        change_set.blocked_reason = None
        notified = notify_change_set_reviewed(session, change_set)

    record_event(
        session,
        actor_type=principal.actor_type,
        actor_ref=principal.actor_ref,
        action="rule_change.reviewed",
        target_type="rule_change",
        target_id=change.id,
        source_id=None,
        changes={
            "decision": payload.decision,
            "change_type": change.change_type,
            "direction": change.direction,
            "notifications_created": notified,
        },
        reason=payload.reason,
    )
    session.commit()
    return get_change_or_404(session, change.id)


def summaries(items: list[RuleChangeSet]) -> list[RuleChangeSetSummary]:
    return [RuleChangeSetSummary.model_validate(item) for item in items]
