"""Rule extraction, evidence persistence and reviewer workflow."""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import AdminPrincipal
from app.models.comparison import RuleChange, RuleChangeSet
from app.models.document import Document, DocumentVersion
from app.models.extraction import DocumentPage, ExtractionRun
from app.models.rule import Rule, RuleCandidate, RuleEvidence, RuleExtractionRun
from app.models.scheme import Scheme
from app.modules.audit.service import record_event
from app.modules.rules import extractor
from app.modules.rules.errors import RuleError
from app.modules.rules.schemas import (
    CandidateRead,
    EvidenceRead,
    RuleCorrectionRequest,
    RuleExtractionResponse,
    RuleRead,
    RuleRunRead,
    RuleScope,
    RuleTemporal,
    RuleVerificationRequest,
)
from app.modules.rules.validation import (
    RuleValidationError,
    canonical_json,
    fingerprint,
    parse_expression,
    rule_fingerprint,
    validate_expression,
)
from app.modules.rules.vocabulary import category_spec

RULE_SCHEMA_VERSION = "ruletrace.rule.v1"


def _now() -> datetime:
    return datetime.now(UTC)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _config(settings: Settings) -> dict[str, Any]:
    return {
        "pipeline_version": settings.rule_pipeline_version,
        "model_name": settings.rule_model_name,
        "model_version": settings.rule_model_version,
        "prompt_version": settings.rule_prompt_version,
        "candidate_confidence": settings.rule_candidate_confidence,
        "schema_version": RULE_SCHEMA_VERSION,
    }


def config_hash(settings: Settings) -> str:
    return _sha256(canonical_json(_config(settings)))


def get_version_or_404(session: Session, version_id: uuid.UUID) -> DocumentVersion:
    version = session.get(DocumentVersion, version_id)
    if version is None:
        raise RuleError(
            404, "document_version_not_found", "No document version exists with that id."
        )
    return version


def get_run_or_404(session: Session, run_id: uuid.UUID) -> RuleExtractionRun:
    run = session.get(RuleExtractionRun, run_id)
    if run is None:
        raise RuleError(404, "rule_run_not_found", "No rule extraction run exists with that id.")
    return run


def get_rule_or_404(session: Session, rule_id: uuid.UUID) -> Rule:
    rule = session.get(Rule, rule_id)
    if rule is None:
        raise RuleError(404, "rule_not_found", "No rule exists with that id.")
    return rule


def _evidence_for(session: Session, rule_id: uuid.UUID) -> list[RuleEvidence]:
    return list(
        session.scalars(
            select(RuleEvidence)
            .where(RuleEvidence.rule_id == rule_id)
            .order_by(RuleEvidence.page_no, RuleEvidence.char_start)
        )
    )


def build_rule_read(session: Session, rule: Rule) -> RuleRead:
    evidence = [EvidenceRead.model_validate(item) for item in _evidence_for(session, rule.id)]
    return RuleRead.model_validate(rule).model_copy(update={"evidence": evidence})


def build_rule_run_read(run: RuleExtractionRun, *, include_raw: bool = False) -> RuleRunRead:
    result = RuleRunRead.model_validate(run)
    return result.model_copy(update={"raw_output": run.raw_output if include_raw else None})


def rules_for_run(session: Session, run_id: uuid.UUID) -> list[Rule]:
    return list(
        session.scalars(
            select(Rule).where(Rule.extraction_run_id == run_id).order_by(Rule.created_at, Rule.id)
        )
    )


def candidates_for_run(session: Session, run_id: uuid.UUID) -> list[RuleCandidate]:
    return list(
        session.scalars(
            select(RuleCandidate)
            .where(RuleCandidate.run_id == run_id)
            .order_by(RuleCandidate.page_no, RuleCandidate.char_start)
        )
    )


def _resolve_scheme_key(session: Session, document: Document) -> str | None:
    if document.scheme_id is None:
        return None
    return session.scalar(select(Scheme.scheme_key).where(Scheme.id == document.scheme_id))


def _evidence_page_text(session: Session, evidence: RuleEvidence) -> str | None:
    return session.scalar(
        select(DocumentPage.text).where(
            DocumentPage.extraction_run_id == evidence.page_run_id,
            DocumentPage.page_no == evidence.page_no,
        )
    )


def _revalidate_evidence(session: Session, rule: Rule) -> list[str]:
    errors: list[str] = []
    evidence = _evidence_for(session, rule.id)
    if not evidence:
        return ["rule has no evidence"]
    for item in evidence:
        text = _evidence_page_text(session, item)
        valid = (
            text is not None
            and 0 <= item.char_start < item.char_end <= len(text)
            and text[item.char_start : item.char_end] == item.quote
        )
        item.validation_state = "valid" if valid else "failed"
        item.validated_at = _now()
        if not valid:
            errors.append(f"evidence on page {item.page_no} no longer matches the page text")
    return errors


def extract_rules(
    session: Session,
    settings: Settings,
    principal: AdminPrincipal,
    version_id: uuid.UUID,
) -> tuple[RuleExtractionRun, list[RuleCandidate], list[Rule], bool]:
    version = get_version_or_404(session, version_id)
    if version.latest_extraction_run_id is None:
        raise RuleError(
            409,
            "no_extracted_text",
            "The version has no extracted page text; extract PDF text before rules.",
        )

    page_run = session.get(ExtractionRun, version.latest_extraction_run_id)
    if page_run is None:
        raise RuleError(409, "no_extracted_text", "The page extraction run is missing.")

    pages = list(
        session.scalars(
            select(DocumentPage)
            .where(DocumentPage.extraction_run_id == page_run.id)
            .order_by(DocumentPage.page_no)
        )
    )
    if not pages:
        raise RuleError(409, "no_extracted_text", "The version has no page text to extract from.")

    text_pages = [
        extractor.PageText(page_no=page.page_no, text=page.text)
        for page in pages
        if not page.is_scanned and page.text.strip()
    ]
    if not text_pages:
        raise RuleError(
            409,
            "ocr_required",
            "Every page is scanned or empty; OCR must run before rule extraction.",
        )

    config = _config(settings)
    digest = _sha256(canonical_json(config))
    existing = session.scalar(
        select(RuleExtractionRun).where(
            RuleExtractionRun.version_id == version.id,
            RuleExtractionRun.config_hash == digest,
        )
    )
    if existing is not None:
        return (
            existing,
            candidates_for_run(session, existing.id),
            rules_for_run(session, existing.id),
            False,
        )

    document = session.get(Document, version.document_id)
    if document is None:
        raise RuleError(409, "document_missing", "The document for this version is missing.")

    run = RuleExtractionRun(
        version_id=version.id,
        page_run_id=page_run.id,
        pipeline_version=settings.rule_pipeline_version,
        model_name=settings.rule_model_name,
        model_version=settings.rule_model_version,
        prompt_version=settings.rule_prompt_version,
        config_hash=digest,
        status="running",
        stats={},
        raw_output={"proposals": [], "config": config},
        started_at=_now(),
    )
    session.add(run)
    session.flush()

    proposals = extractor.extract_candidates(text_pages)
    page_texts = {page.page_no: page.text for page in pages}
    scheme_key = _resolve_scheme_key(session, document)
    scope = RuleScope().model_dump()
    temporal = RuleTemporal().model_dump(exclude_none=True)

    stats = {
        "pages_considered": len(text_pages),
        "pages_skipped": len(pages) - len(text_pages),
        "candidates": 0,
        "valid": 0,
        "needs_review": 0,
        "candidate": 0,
        "rejected": 0,
        "duplicates": 0,
        "rules_created": 0,
    }
    seen_fingerprints: set[str] = set()

    for proposal in proposals:
        stats["candidates"] += 1
        spec = category_spec(proposal.category)
        assert spec is not None
        expression = parse_expression_safe(proposal.logic_payload())
        candidate_payload = (
            expression.model_dump(mode="json")
            if expression is not None
            else proposal.logic_payload()
        )
        candidate_fp = fingerprint(
            proposal.category, spec.concept_key, proposal.quote, candidate_payload
        )
        if candidate_fp in seen_fingerprints:
            stats["duplicates"] += 1
            continue
        seen_fingerprints.add(candidate_fp)

        page_text = page_texts.get(proposal.page_no, "")
        quote_valid = (
            0 <= proposal.char_start < proposal.char_end <= len(page_text)
            and page_text[proposal.char_start : proposal.char_end] == proposal.quote
        )

        validation_detail: str | None = None
        validation_status = "valid"
        if not quote_valid:
            validation_status = "invalid_quote"
            validation_detail = "The quoted text does not match the stored page at those offsets."
        elif expression is None:
            validation_status = "invalid_schema"
            validation_detail = "The proposal does not satisfy the strict rule schema."
        else:
            errors = validate_expression(
                expression, [proposal.quote], list(proposal.ambiguity_flags)
            )
            if errors:
                validation_status = "invalid_schema"
                validation_detail = "; ".join(errors[:5])

        candidate = RuleCandidate(
            run_id=run.id,
            version_id=version.id,
            candidate_fingerprint=candidate_fp,
            category=proposal.category,
            concept_key=spec.concept_key,
            proposed_payload=candidate_payload,
            page_no=proposal.page_no,
            char_start=proposal.char_start,
            char_end=proposal.char_end,
            quote=proposal.quote,
            quote_sha256=_sha256(proposal.quote),
            method="deterministic",
            confidence=Decimal(str(proposal.confidence)),
            validation_status=validation_status,
            validation_detail=validation_detail,
        )

        if validation_status != "valid":
            stats["rejected"] += 1
            session.add(candidate)
            continue

        assert expression is not None
        logic = expression.model_dump(mode="json")
        item_fp = rule_fingerprint(
            version_id=str(version.id),
            category=proposal.category,
            concept_key=spec.concept_key,
            logic=logic,
            scope=scope,
            modality=proposal.modality,
            ambiguity_flags=list(proposal.ambiguity_flags),
        )
        duplicate = session.scalar(
            select(Rule.id).where(Rule.version_id == version.id, Rule.rule_fingerprint == item_fp)
        )
        if duplicate is not None:
            candidate.validation_status = "duplicate"
            candidate.validation_detail = "An identical rule already exists for this version."
            stats["duplicates"] += 1
            session.add(candidate)
            continue

        needs_review = (
            bool(proposal.ambiguity_flags)
            or proposal.confidence < settings.rule_candidate_confidence
        )
        rule = Rule(
            version_id=version.id,
            document_id=document.id,
            extraction_run_id=run.id,
            candidate_fingerprint=candidate_fp,
            scheme_key=scheme_key,
            category=proposal.category,
            concept_key=spec.concept_key,
            rule_schema_version=RULE_SCHEMA_VERSION,
            subject=proposal.fact,
            logic=logic,
            scope=scope,
            modality=proposal.modality,
            temporal=temporal,
            exceptions=[],
            ambiguity_flags=list(proposal.ambiguity_flags),
            evidence_quality="text",
            extraction_confidence=Decimal(str(proposal.confidence)),
            extraction_method="deterministic",
            verification_status="needs_review" if needs_review else "candidate",
            revision_no=1,
            rule_fingerprint=item_fp,
            is_fictional=document.is_fictional,
        )
        session.add(rule)
        session.flush()

        session.add(
            RuleEvidence(
                rule_id=rule.id,
                page_run_id=page_run.id,
                version_id=version.id,
                page_no=proposal.page_no,
                char_start=proposal.char_start,
                char_end=proposal.char_end,
                quote=proposal.quote,
                quote_sha256=_sha256(proposal.quote),
                evidence_quality="text",
                validated_at=_now(),
                validation_state="valid",
            )
        )
        candidate.promoted_rule_id = rule.id
        session.add(candidate)
        stats["rules_created"] += 1
        if needs_review:
            stats["needs_review"] += 1
        else:
            stats["candidate"] += 1

    run.status = "partial" if stats["pages_skipped"] else "succeeded"
    run.stats = stats
    run.raw_output = {
        "config": config,
        "page_run_id": str(page_run.id),
        "proposals": [proposal.to_audit_dict() for proposal in proposals],
    }
    run.finished_at = _now()

    record_event(
        session,
        actor_type=principal.actor_type,
        actor_ref=principal.actor_ref,
        action="rules.extracted",
        target_type="document_version",
        target_id=version.id,
        source_id=document.source_id,
        changes={
            "run_id": run.id,
            "model_name": run.model_name,
            "model_version": run.model_version,
            "prompt_version": run.prompt_version,
            "stats": stats,
        },
        reason="Structured candidates extracted; nothing was auto-verified.",
    )
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        existing = session.scalar(
            select(RuleExtractionRun).where(
                RuleExtractionRun.version_id == version.id,
                RuleExtractionRun.config_hash == digest,
            )
        )
        if existing is None:
            raise RuleError(
                409, "extraction_conflict", "A concurrent run created a conflict."
            ) from exc
        return (
            existing,
            candidates_for_run(session, existing.id),
            rules_for_run(session, existing.id),
            False,
        )

    return (
        run,
        candidates_for_run(session, run.id),
        rules_for_run(session, run.id),
        True,
    )


def parse_expression_safe(payload: dict[str, Any]) -> Any | None:
    try:
        return parse_expression(payload)
    except RuleValidationError:
        return None


def build_extraction_response(
    session: Session,
    run: RuleExtractionRun,
    candidates: list[RuleCandidate],
    rules: list[Rule],
    *,
    created: bool,
    include_raw: bool = True,
) -> RuleExtractionResponse:
    return RuleExtractionResponse(
        run=build_rule_run_read(run, include_raw=include_raw),
        candidates=[CandidateRead.model_validate(item) for item in candidates],
        rules=[build_rule_read(session, item) for item in rules],
        created=created,
    )


def list_runs(
    session: Session, version_id: uuid.UUID, *, limit: int = 25, offset: int = 0
) -> tuple[list[RuleExtractionRun], int]:
    get_version_or_404(session, version_id)
    total = int(
        session.scalar(
            select(func.count())
            .select_from(RuleExtractionRun)
            .where(RuleExtractionRun.version_id == version_id)
        )
        or 0
    )
    items = list(
        session.scalars(
            select(RuleExtractionRun)
            .where(RuleExtractionRun.version_id == version_id)
            .order_by(RuleExtractionRun.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    return items, total


def list_candidates(
    session: Session, run_id: uuid.UUID, *, limit: int = 100, offset: int = 0
) -> tuple[list[RuleCandidate], int]:
    get_run_or_404(session, run_id)
    total = int(
        session.scalar(
            select(func.count()).select_from(RuleCandidate).where(RuleCandidate.run_id == run_id)
        )
        or 0
    )
    items = list(
        session.scalars(
            select(RuleCandidate)
            .where(RuleCandidate.run_id == run_id)
            .order_by(RuleCandidate.page_no, RuleCandidate.char_start)
            .limit(limit)
            .offset(offset)
        )
    )
    return items, total


def list_rules(
    session: Session,
    *,
    version_id: uuid.UUID | None = None,
    document_id: uuid.UUID | None = None,
    category: str | None = None,
    verification_status: str | None = None,
    concept_key: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[Rule], int]:
    stmt = select(Rule)
    count_stmt = select(func.count()).select_from(Rule)
    conditions = []
    if version_id is not None:
        conditions.append(Rule.version_id == version_id)
    if document_id is not None:
        conditions.append(Rule.document_id == document_id)
    if category is not None:
        conditions.append(Rule.category == category)
    if verification_status is not None:
        conditions.append(Rule.verification_status == verification_status)
    if concept_key is not None:
        conditions.append(Rule.concept_key == concept_key)
    for condition in conditions:
        stmt = stmt.where(condition)
        count_stmt = count_stmt.where(condition)

    total = int(session.scalar(count_stmt) or 0)
    items = list(
        session.scalars(stmt.order_by(Rule.created_at.desc(), Rule.id).limit(limit).offset(offset))
    )
    return items, total


def correct_rule(
    session: Session,
    principal: AdminPrincipal,
    rule_id: uuid.UUID,
    payload: RuleCorrectionRequest,
) -> Rule:
    rule = get_rule_or_404(session, rule_id)
    if rule.verification_status == "superseded":
        raise RuleError(409, "rule_superseded", "A superseded rule cannot be corrected again.")
    evidence = _evidence_for(session, rule.id)
    if not evidence:
        raise RuleError(422, "evidence_required", "The rule has no evidence to preserve.")

    logic_payload = payload.logic if payload.logic is not None else rule.logic
    expression = parse_expression_safe(logic_payload)
    if expression is None:
        raise RuleError(
            422,
            "invalid_rule_schema",
            "The corrected logic does not satisfy the strict rule schema.",
        )

    scope = payload.scope.model_dump() if payload.scope is not None else dict(rule.scope)
    modality = payload.modality or rule.modality
    temporal = (
        payload.temporal.model_dump(exclude_none=True)
        if payload.temporal is not None
        else dict(rule.temporal)
    )
    flags = (
        list(payload.ambiguity_flags)
        if payload.ambiguity_flags is not None
        else list(rule.ambiguity_flags)
    )
    logic = expression.model_dump(mode="json")

    errors = validate_expression(expression, [item.quote for item in evidence], flags)
    if errors:
        raise RuleError(422, "invalid_rule_schema", "; ".join(errors[:5]))

    item_fp = rule_fingerprint(
        version_id=str(rule.version_id),
        category=rule.category,
        concept_key=rule.concept_key,
        logic=logic,
        scope=scope,
        modality=modality,
        ambiguity_flags=flags,
    )
    if item_fp == rule.rule_fingerprint:
        raise RuleError(
            422, "no_change", "The correction does not change any rule content; add a revision."
        )

    for item in evidence:
        text = _evidence_page_text(session, item)
        if (
            text is None
            or not (0 <= item.char_start < item.char_end <= len(text))
            or text[item.char_start : item.char_end] != item.quote
        ):
            item.validation_state = "failed"
            item.validated_at = _now()
            session.commit()
            raise RuleError(
                422,
                "evidence_stale",
                "The stored evidence no longer matches the page text; re-extract or repair it.",
            )

    revision = Rule(
        version_id=rule.version_id,
        document_id=rule.document_id,
        extraction_run_id=rule.extraction_run_id,
        candidate_fingerprint=rule.candidate_fingerprint,
        scheme_key=rule.scheme_key,
        category=rule.category,
        concept_key=rule.concept_key,
        rule_schema_version=RULE_SCHEMA_VERSION,
        subject=reason_subject(expression),
        logic=logic,
        scope=scope,
        modality=modality,
        temporal=temporal,
        exceptions=list(rule.exceptions),
        ambiguity_flags=flags,
        evidence_quality=rule.evidence_quality,
        extraction_confidence=rule.extraction_confidence,
        extraction_method="reviewer_authored",
        verification_status="under_review",
        supersedes_rule_id=rule.id,
        revision_no=rule.revision_no + 1,
        rule_fingerprint=item_fp,
        review_note=payload.note,
        is_fictional=rule.is_fictional,
    )
    session.add(revision)
    session.flush()

    for item in evidence:
        session.add(
            RuleEvidence(
                rule_id=revision.id,
                page_run_id=item.page_run_id,
                version_id=item.version_id,
                page_no=item.page_no,
                char_start=item.char_start,
                char_end=item.char_end,
                quote=item.quote,
                quote_sha256=item.quote_sha256,
                evidence_quality=item.evidence_quality,
                validated_at=_now(),
                validation_state="valid",
            )
        )

    previous_status = rule.verification_status
    rule.verification_status = "superseded"

    dependent_changes = list(
        session.scalars(
            select(RuleChange).where(
                or_(
                    RuleChange.before_rule_id == rule.id,
                    RuleChange.after_rule_id == rule.id,
                )
            )
        )
    )
    for change in dependent_changes:
        change.verification_status = "needs_review"
        change.review_note = "The underlying rule was corrected; re-review this comparison."
    dependent_sets = {
        change_set
        for change in dependent_changes
        if (change_set := session.get(RuleChangeSet, change.change_set_id)) is not None
    }
    for change_set in dependent_sets:
        change_set.status = "blocked"
        change_set.requires_review = True
        change_set.blocked_reason = (
            "A rule used by this comparison was corrected; re-run or re-review the comparison."
        )

    record_event(
        session,
        actor_type=principal.actor_type,
        actor_ref=principal.actor_ref,
        action="rule.corrected",
        target_type="rule",
        target_id=revision.id,
        source_id=None,
        changes={
            "supersedes_rule_id": rule.id,
            "previous_status": previous_status,
            "revision_no": revision.revision_no,
            "before_logic": rule.logic,
            "after_logic": revision.logic,
            "dependent_changes_withdrawn": len(dependent_changes),
        },
        reason=payload.note,
    )
    session.commit()
    return get_rule_or_404(session, revision.id)


def reason_subject(expression: Any) -> str:
    if hasattr(expression, "fact"):
        return str(expression.fact)
    return "multi_condition"


def decide_rule(
    session: Session,
    principal: AdminPrincipal,
    rule_id: uuid.UUID,
    payload: RuleVerificationRequest,
) -> Rule:
    rule = get_rule_or_404(session, rule_id)
    if rule.verification_status == "superseded":
        raise RuleError(409, "rule_superseded", "A superseded rule cannot be verified.")
    if rule.verification_status == "verified" and payload.decision == "verified":
        raise RuleError(409, "already_verified", "The rule is already verified.")

    if payload.decision == "verified":
        if rule.verification_status not in {"candidate", "needs_review", "under_review"}:
            raise RuleError(
                409,
                "invalid_verification_transition",
                "Only candidate, needs-review or under-review rules can be verified.",
            )
        errors = _revalidate_evidence(session, rule)
        if errors:
            # Persist the failed validation state so reviewers can see why the
            # rule could not be verified; the rule status itself is unchanged.
            session.commit()
            raise RuleError(422, "evidence_invalid", "; ".join(errors[:5]))

    rule.verification_status = payload.decision
    rule.review_note = payload.reason
    if payload.decision == "verified":
        rule.verified_at = _now()
        rule.verified_by_ref = principal.actor_ref
    else:
        rule.verified_at = None
        rule.verified_by_ref = None

    record_event(
        session,
        actor_type=principal.actor_type,
        actor_ref=principal.actor_ref,
        action="rule.verification_decided",
        target_type="rule",
        target_id=rule.id,
        source_id=None,
        changes={
            "decision": payload.decision,
            "extraction_confidence": str(rule.extraction_confidence),
        },
        reason=payload.reason,
    )
    session.commit()
    return get_rule_or_404(session, rule.id)
