"""Applicant profile management and impact assessment orchestration.

The service stores only typed, consented facts; it never derives a fact from
another and never writes an eligibility verdict. All classification happens in
the pure :mod:`app.modules.impact.engine`.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import RegistryError
from app.core.security import AdminPrincipal
from app.models.comparison import RuleChange, RuleChangeSet
from app.models.document import Document, DocumentVersion
from app.models.impact import ApplicantProfile, ImpactAssessment, ImpactFactor, SavedScholarship
from app.models.rule import Rule, RuleEvidence, RuleExtractionRun
from app.models.scheme import Scheme
from app.models.source import Source
from app.modules.audit.service import record_event
from app.modules.impact import engine, explanation
from app.modules.impact.facts import FACTS_SCHEMA_VERSION, validate_facts
from app.modules.impact.schemas import (
    AssessmentRequest,
    ImpactAssessmentRead,
    ImpactFactorRead,
    ProfileCorrection,
    ProfileCreate,
    SavedScholarshipCreate,
)

METHODOLOGY_VERSION = engine.METHODOLOGY_VERSION


def _now() -> datetime:
    return datetime.now(UTC)


def _canonical(payload: Any) -> str:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _facts_hash(facts: dict[str, Any]) -> str:
    return _sha256(_canonical(facts))


# --- profiles -------------------------------------------------------------


def get_profile_or_404(
    session: Session, profile_id: uuid.UUID, *, allow_deleted: bool = False
) -> ApplicantProfile:
    profile = session.get(ApplicantProfile, profile_id)
    if profile is None or (profile.deleted_at is not None and not allow_deleted):
        raise RegistryError(404, "profile_not_found", "No saved profile exists with that id.")
    return profile


def owner_ref_for_user(user_id: uuid.UUID) -> str:
    return f"user:{user_id}"


def create_profile(
    session: Session,
    principal: AdminPrincipal,
    payload: ProfileCreate,
    *,
    owner_ref: str | None = None,
) -> ApplicantProfile:
    if not payload.declared:
        raise RegistryError(
            422,
            "facts_not_declared",
            "The request must confirm that the applicant entered these facts.",
        )
    if not payload.consent:
        raise RegistryError(
            422,
            "consent_required",
            "Saving a profile requires explicit consent to store the declared facts.",
        )
    facts = validate_facts(payload.facts)
    profile = ApplicantProfile(
        owner_ref=owner_ref or principal.actor_ref,
        facts=facts,
        facts_schema_version=FACTS_SCHEMA_VERSION,
        facts_hash=_facts_hash(facts),
        as_of=payload.as_of,
        consent_version=payload.consent_version,
        consented_at=_now(),
    )
    session.add(profile)
    session.flush()
    record_event(
        session,
        actor_type=principal.actor_type,
        actor_ref=principal.actor_ref,
        action="profile.created",
        target_type="applicant_profile",
        target_id=profile.id,
        source_id=None,
        changes={
            "fact_keys": sorted(facts),
            "consent_version": payload.consent_version,
            "schema_version": FACTS_SCHEMA_VERSION,
        },
        reason="Applicant saved a minimal, self-declared profile with consent.",
    )
    session.commit()
    return profile


def correct_profile(
    session: Session,
    principal: AdminPrincipal,
    profile_id: uuid.UUID,
    payload: ProfileCorrection,
) -> ApplicantProfile:
    profile = get_profile_or_404(session, profile_id)
    if payload.facts is None and payload.as_of is None:
        raise RegistryError(422, "no_changes", "Provide facts or an as-of date to correct.")

    previous_keys = sorted((profile.facts or {}).keys())
    if payload.facts is not None:
        facts = validate_facts(payload.facts)
        profile.facts = facts
        profile.facts_hash = _facts_hash(facts)
        profile.facts_schema_version = FACTS_SCHEMA_VERSION
    if payload.as_of is not None:
        profile.as_of = payload.as_of
    profile.updated_at = _now()
    session.flush()

    record_event(
        session,
        actor_type=principal.actor_type,
        actor_ref=principal.actor_ref,
        action="profile.corrected",
        target_type="applicant_profile",
        target_id=profile.id,
        source_id=None,
        changes={
            "previous_fact_keys": previous_keys,
            "current_fact_keys": sorted((profile.facts or {}).keys()),
            "note": payload.note,
        },
        reason="Applicant corrected their saved information. Fact values are not logged.",
    )
    session.commit()
    return profile


def delete_profile(
    session: Session, principal: AdminPrincipal, profile_id: uuid.UUID
) -> ApplicantProfile:
    profile = get_profile_or_404(session, profile_id, allow_deleted=True)
    if profile.deleted_at is None:
        profile.deleted_at = _now()
        record_event(
            session,
            actor_type=principal.actor_type,
            actor_ref=principal.actor_ref,
            action="profile.deleted",
            target_type="applicant_profile",
            target_id=profile.id,
            source_id=None,
            changes={"deleted": True},
            reason="Applicant withdrew consent. The audit tombstone contains no facts.",
        )
        session.commit()
    return profile


def list_profiles(
    session: Session,
    *,
    owner_ref: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[ApplicantProfile], int]:
    condition = ApplicantProfile.deleted_at.is_(None)
    if owner_ref is not None:
        condition = condition & (ApplicantProfile.owner_ref == owner_ref)
    total = int(
        session.scalar(select(func.count()).select_from(ApplicantProfile).where(condition)) or 0
    )
    items = list(
        session.scalars(
            select(ApplicantProfile)
            .where(condition)
            .order_by(ApplicantProfile.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return items, total


def get_owned_profile_or_404(
    session: Session, profile_id: uuid.UUID, owner_ref: str
) -> ApplicantProfile:
    profile = get_profile_or_404(session, profile_id)
    if profile.owner_ref != owner_ref:
        # Do not reveal whether another account's profile exists.
        raise RegistryError(404, "profile_not_found", "No saved profile exists with that id.")
    return profile


# --- saved scholarships ---------------------------------------------------


def save_scholarship(
    session: Session,
    principal: AdminPrincipal,
    profile_id: uuid.UUID,
    payload: SavedScholarshipCreate,
) -> SavedScholarship:
    profile = get_profile_or_404(session, profile_id)
    if payload.scheme_id is None and payload.change_set_id is None:
        raise RegistryError(
            422,
            "target_required",
            "Save a scheme, a change set, or both.",
        )
    if payload.scheme_id is not None and session.get(Scheme, payload.scheme_id) is None:
        raise RegistryError(404, "scheme_not_found", "No scheme exists with that id.")

    change_set = None
    if payload.change_set_id is not None:
        change_set = session.get(RuleChangeSet, payload.change_set_id)
        if change_set is None:
            raise RegistryError(404, "change_set_not_found", "No comparison exists with that id.")
        document = session.get(Document, change_set.document_id)
        if (
            payload.scheme_id is not None
            and document is not None
            and document.scheme_id is not None
            and document.scheme_id != payload.scheme_id
        ):
            raise RegistryError(
                422,
                "scheme_mismatch",
                "The change set does not belong to the selected scheme.",
            )

    saved = SavedScholarship(
        profile_id=profile.id,
        scheme_id=payload.scheme_id,
        change_set_id=payload.change_set_id,
        label=payload.label,
    )
    session.add(saved)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise RegistryError(
            409,
            "scholarship_already_saved",
            "This profile already saved that scholarship target.",
        ) from exc

    record_event(
        session,
        actor_type=principal.actor_type,
        actor_ref=principal.actor_ref,
        action="profile.scholarship_saved",
        target_type="saved_scholarship",
        target_id=saved.id,
        source_id=None,
        changes={"scheme_id": payload.scheme_id, "change_set_id": payload.change_set_id},
        reason="Applicant saved a scholarship to track. No eligibility value is stored.",
    )
    session.commit()
    return saved


def list_saved_scholarships(session: Session, profile_id: uuid.UUID) -> list[SavedScholarship]:
    get_profile_or_404(session, profile_id)
    return list(
        session.scalars(
            select(SavedScholarship)
            .where(
                SavedScholarship.profile_id == profile_id,
                SavedScholarship.deleted_at.is_(None),
            )
            .order_by(SavedScholarship.created_at)
        )
    )


def get_saved_or_404(session: Session, saved_id: uuid.UUID) -> SavedScholarship:
    saved = session.get(SavedScholarship, saved_id)
    if saved is None or saved.deleted_at is not None:
        raise RegistryError(
            404, "saved_scholarship_not_found", "No saved scholarship exists with that id."
        )
    return saved


def delete_saved_scholarship(
    session: Session, principal: AdminPrincipal, saved_id: uuid.UUID
) -> SavedScholarship:
    saved = session.get(SavedScholarship, saved_id)
    if saved is None or saved.deleted_at is not None:
        raise RegistryError(
            404, "saved_scholarship_not_found", "No saved scholarship exists with that id."
        )
    saved.deleted_at = _now()
    record_event(
        session,
        actor_type=principal.actor_type,
        actor_ref=principal.actor_ref,
        action="profile.scholarship_removed",
        target_type="saved_scholarship",
        target_id=saved.id,
        source_id=None,
        changes={"deleted": True},
        reason="Applicant stopped tracking this scholarship.",
    )
    session.commit()
    return saved


# --- assessment -----------------------------------------------------------


def get_change_set_or_404(session: Session, change_set_id: uuid.UUID) -> RuleChangeSet:
    change_set = session.get(RuleChangeSet, change_set_id)
    if change_set is None:
        raise RegistryError(404, "change_set_not_found", "No comparison exists with that id.")
    return change_set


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


def _rules_for_changes(session: Session, change_set_id: uuid.UUID) -> list[RuleChange]:
    return list(
        session.scalars(
            select(RuleChange)
            .where(RuleChange.change_set_id == change_set_id)
            .order_by(RuleChange.created_at, RuleChange.id)
        )
    )


def _rule_logic(
    session: Session, rule_id: uuid.UUID | None, snapshot: dict[str, Any] | None
) -> tuple[dict[str, Any] | None, list[Any]]:
    if snapshot is not None:
        return snapshot.get("logic"), list(snapshot.get("exceptions") or [])
    if rule_id is None:
        return None, []
    rule = session.get(Rule, rule_id)
    if rule is None:
        return None, []
    return rule.logic, list(rule.exceptions or [])


def _change_input(session: Session, change: RuleChange) -> engine.ChangeInput:
    before_logic, before_exceptions = _rule_logic(
        session, change.before_rule_id, change.before_snapshot
    )
    after_logic, after_exceptions = _rule_logic(
        session, change.after_rule_id, change.after_snapshot
    )
    return engine.ChangeInput(
        rule_change_id=str(change.id),
        change_type=change.change_type,
        concept_key=change.concept_key,
        category=change.category,
        direction=change.direction,
        verification_status=change.verification_status,
        before_logic=before_logic,
        after_logic=after_logic,
        old_value=change.old_value,
        new_value=change.new_value,
        old_evidence=_as_evidence(change.old_evidence),
        new_evidence=_as_evidence(change.new_evidence),
        before_exceptions=before_exceptions,
        after_exceptions=after_exceptions,
        substantive=bool(change.substantive),
    )


def _as_evidence(items: Any) -> list[dict[str, Any]]:
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict)]


def _unchanged_rules(
    session: Session,
    change_set: RuleChangeSet,
    changed_concepts: set[str],
    fact_keys: set[str],
) -> list[engine.UnchangedRuleInput]:
    if not fact_keys:
        return []
    run_id = _latest_rule_run_id(session, change_set.to_version_id)
    stmt = select(Rule).where(
        Rule.version_id == change_set.to_version_id,
        Rule.verification_status == "verified",
        Rule.subject.in_(sorted(fact_keys)),
    )
    if run_id is not None:
        stmt = stmt.where(Rule.extraction_run_id == run_id)
    rules = [
        rule
        for rule in session.scalars(stmt.order_by(Rule.created_at, Rule.id))
        if rule.concept_key not in changed_concepts
    ][:5]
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

    result: list[engine.UnchangedRuleInput] = []
    for rule in rules:
        evidence = by_rule.get(rule.id, [])
        result.append(
            engine.UnchangedRuleInput(
                concept_key=rule.concept_key,
                subject=rule.subject,
                quote=evidence[0].quote if evidence else None,
                page_no=evidence[0].page_no if evidence else None,
                evidence=[
                    {
                        "page_no": item.page_no,
                        "char_start": item.char_start,
                        "char_end": item.char_end,
                        "quote": item.quote,
                        "quality": item.evidence_quality,
                        "validation_state": item.validation_state,
                    }
                    for item in evidence
                ],
            )
        )
    return result


def create_assessment(
    session: Session,
    principal: AdminPrincipal,
    payload: AssessmentRequest,
    *,
    published_only: bool = False,
) -> ImpactAssessment:
    profile = get_profile_or_404(session, payload.profile_id)
    change_set = get_change_set_or_404(session, payload.change_set_id)

    if published_only:
        document = session.get(Document, change_set.document_id)
        source = session.get(Source, document.source_id) if document is not None else None
        if (
            change_set.status != "reviewed"
            or document is None
            or source is None
            or source.approved_at is None
        ):
            # The applicant surface only sees published comparisons. Do not reveal
            # whether an unreviewed comparison exists.
            raise RegistryError(
                404,
                "change_set_not_published",
                "No published change set exists with that id.",
            )

    saved: SavedScholarship | None = None
    if payload.saved_scholarship_id is not None:
        saved = get_saved_or_404(session, payload.saved_scholarship_id)
        if saved.profile_id != profile.id:
            raise RegistryError(
                422,
                "saved_scholarship_mismatch",
                "The saved scholarship belongs to a different profile.",
            )
        if saved.change_set_id is not None and saved.change_set_id != change_set.id:
            raise RegistryError(
                422,
                "change_set_mismatch",
                "The saved scholarship tracks a different change set.",
            )

    stored_changes = _rules_for_changes(session, change_set.id)
    if published_only:
        stored_changes = [
            change for change in stored_changes if change.verification_status == "verified"
        ]
        if not any(
            change.substantive and change.change_type != "editorial_change"
            for change in stored_changes
        ):
            raise RegistryError(
                409,
                "no_verified_changes",
                "This change set has no verified substantive changes to assess.",
            )
    changes = [_change_input(session, change) for change in stored_changes]
    changed_concepts = {change.concept_key for change in changes}
    declared_keys = {key for key, value in (profile.facts or {}).items() if value is not None}
    unchanged = _unchanged_rules(session, change_set, changed_concepts, declared_keys)

    to_version = session.get(DocumentVersion, change_set.to_version_id)
    official_source_url = to_version.final_url if to_version is not None else None

    tracked = saved is not None and (
        saved.change_set_id == change_set.id or saved.scheme_id is not None
    )
    result = engine.assess(
        profile.facts or {},
        changes,
        unchanged,
        tracked=tracked,
        official_source_url=official_source_url,
    )
    text, provider = explanation.render_with(result)
    result.explanation = text
    result.explanation_provider = provider

    input_hash = _sha256(
        _canonical(
            {
                "profile_facts_hash": profile.facts_hash,
                "change_set_id": str(change_set.id),
                "methodology_version": METHODOLOGY_VERSION,
                "change_ids": sorted(change.rule_change_id for change in changes),
            }
        )
    )
    assessment = ImpactAssessment(
        change_set_id=change_set.id,
        profile_id=profile.id,
        saved_scholarship_id=saved.id if saved is not None else None,
        outcome_class=result.outcome_class,
        outcome=result.outcome,
        requires_review=result.requires_review,
        outcome_label=result.outcome_label,
        outcome_reason=result.outcome_reason,
        methodology_version=result.methodology_version,
        profile_snapshot_hash=profile.facts_hash,
        input_hash=input_hash,
        facts_used=result.facts_used,
        affected_rule_change_ids=[change["rule_change_id"] for change in result.affected_changes],
        unknowns=result.unknowns,
        unchanged_context=result.unchanged_context,
        affected_changes=result.affected_changes,
        next_steps=result.next_steps,
        scope_note=result.scope_note,
        official_source_url=result.official_source_url,
        disclaimer=result.disclaimer,
        explanation=result.explanation,
        explanation_provider=result.explanation_provider,
        rules_evaluated=result.rules_evaluated,
        rules_unknown=result.rules_unknown,
    )
    session.add(assessment)
    session.flush()

    for factor in result.factors:
        session.add(
            ImpactFactor(
                assessment_id=assessment.id,
                rule_change_id=uuid.UUID(factor.rule_change_id) if factor.rule_change_id else None,
                fact_key=factor.fact_key,
                evaluation_before=factor.evaluation_before,
                evaluation_after=factor.evaluation_after,
                contribution=factor.contribution,
                detail=factor.detail,
            )
        )

    record_event(
        session,
        actor_type=principal.actor_type,
        actor_ref=principal.actor_ref,
        action="impact.assessed",
        target_type="impact_assessment",
        target_id=assessment.id,
        source_id=None,
        changes={
            "change_set_id": change_set.id,
            "outcome": result.outcome,
            "outcome_class": result.outcome_class,
            "requires_review": result.requires_review,
            "rules_evaluated": result.rules_evaluated,
            "rules_unknown": result.rules_unknown,
            "fact_keys": result.facts_used,
        },
        reason=(
            "Deterministic differential assessment produced. No eligibility verdict was "
            "computed or stored."
        ),
    )
    session.commit()
    return assessment


def get_owned_assessment_or_404(
    session: Session, assessment_id: uuid.UUID, owner_ref: str
) -> ImpactAssessment:
    assessment = get_assessment_or_404(session, assessment_id)
    profile = (
        session.get(ApplicantProfile, assessment.profile_id) if assessment.profile_id else None
    )
    if profile is None or profile.owner_ref != owner_ref:
        raise RegistryError(
            404, "impact_assessment_not_found", "No impact assessment exists with that id."
        )
    return assessment


def get_assessment_or_404(session: Session, assessment_id: uuid.UUID) -> ImpactAssessment:
    assessment = session.get(ImpactAssessment, assessment_id)
    if assessment is None:
        raise RegistryError(
            404, "impact_assessment_not_found", "No impact assessment exists with that id."
        )
    return assessment


def build_assessment_read(session: Session, assessment: ImpactAssessment) -> ImpactAssessmentRead:
    factors = list(
        session.scalars(
            select(ImpactFactor)
            .where(ImpactFactor.assessment_id == assessment.id)
            .order_by(ImpactFactor.created_at, ImpactFactor.id)
        )
    )
    return ImpactAssessmentRead.model_validate(assessment).model_copy(
        update={"factors": [ImpactFactorRead.model_validate(item) for item in factors]}
    )


def list_assessments(
    session: Session,
    *,
    profile_id: uuid.UUID | None = None,
    change_set_id: uuid.UUID | None = None,
    owner_ref: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[ImpactAssessment], int]:
    conditions = []
    if profile_id is not None:
        conditions.append(ImpactAssessment.profile_id == profile_id)
    if change_set_id is not None:
        conditions.append(ImpactAssessment.change_set_id == change_set_id)
    if owner_ref is not None:
        conditions.append(ApplicantProfile.owner_ref == owner_ref)
    stmt = select(ImpactAssessment)
    count_stmt = select(func.count()).select_from(ImpactAssessment)
    if owner_ref is not None:
        stmt = stmt.join(ApplicantProfile, ApplicantProfile.id == ImpactAssessment.profile_id)
        count_stmt = count_stmt.join(
            ApplicantProfile, ApplicantProfile.id == ImpactAssessment.profile_id
        )
    for condition in conditions:
        stmt = stmt.where(condition)
        count_stmt = count_stmt.where(condition)
    total = int(session.scalar(count_stmt) or 0)
    items = list(
        session.scalars(
            stmt.order_by(ImpactAssessment.created_at.desc()).limit(limit).offset(offset)
        )
    )
    return items, total


def methodology() -> dict[str, Any]:
    return {
        "methodology_version": METHODOLOGY_VERSION,
        "outcomes": list(engine.OUTCOMES),
        "outcome_classes": list(engine.OUTCOME_CLASSES),
        "logic": (
            "Three-valued logic (true / false / unknown). A fact that was not declared is "
            "unknown, never false. Kleene ALL/ANY/NONE semantics are used and unknown "
            "propagates. Only changed rule conditions are evaluated differentially; unchanged "
            "conditions are shown as context."
        ),
        "prohibited_outputs": [
            "eligibility decisions",
            "approval probabilities or guarantees",
            "applicant ranking",
            "population-wide statistics",
            "inferred sensitive characteristics",
        ],
        "explanation": (
            "The outcome is computed deterministically from declared facts and verified rule "
            "changes before any prose is generated. A language model may only rewrite the "
            "readable explanation from that validated result; it cannot change the outcome, "
            "the values, the evidence or the unknowns."
        ),
    }
