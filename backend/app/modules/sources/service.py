"""Source registry business rules."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings
from app.core.errors import RegistryError
from app.core.security import AdminPrincipal
from app.models.audit import AuditEvent
from app.models.scheme import Scheme
from app.models.source import Source
from app.modules.audit.service import record_event
from app.modules.sources.schemas import (
    ApprovalRequest,
    CheckOutcomeRequest,
    SchemeCreate,
    SourceCreate,
    SourceUpdate,
    StatusChangeRequest,
)
from app.modules.sources.validation import (
    assert_government_suffix,
    validate_base_url,
    validate_listing_urls,
)

_SECURITY_FIELDS = {"base_url", "allowed_domains", "trust_tier"}


def _now() -> datetime:
    return datetime.now(UTC)


def _snapshot(source: Source) -> dict[str, Any]:
    return {
        "slug": source.slug,
        "name": source.name,
        "issuing_authority": source.issuing_authority,
        "base_url": source.base_url,
        "allowed_domains": list(source.allowed_domains),
        "trust_tier": source.trust_tier,
        "source_type": source.source_type,
        "monitoring_status": source.monitoring_status,
        "monitoring_interval_minutes": source.monitoring_interval_minutes,
        "approved_by_ref": source.approved_by_ref,
        "approved_at": source.approved_at,
    }


def get_source(session: Session, source_id: uuid.UUID) -> Source:
    source = session.scalars(
        select(Source).where(Source.id == source_id).options(selectinload(Source.schemes))
    ).first()
    if source is None:
        raise RegistryError(404, "source_not_found", "No source exists with that id.")
    return source


def _get_scheme(session: Session, scheme_id: uuid.UUID) -> Scheme:
    scheme = session.get(Scheme, scheme_id)
    if scheme is None:
        raise RegistryError(404, "scheme_not_found", "No scheme exists with that id.")
    return scheme


def _assert_domains(settings: Settings, domains: list[str]) -> None:
    for domain in domains:
        assert_government_suffix(domain, settings.source_domain_suffix_list)


def create_source(
    session: Session,
    settings: Settings,
    principal: AdminPrincipal,
    payload: SourceCreate,
) -> Source:
    domains = list(payload.allowed_domains)
    _assert_domains(settings, domains)
    base_url = validate_base_url(payload.base_url, domains, settings.source_domain_suffix_list)
    validate_listing_urls(payload.listing_urls, domains, settings.source_domain_suffix_list)

    source = Source(
        slug=payload.slug,
        name=payload.name,
        issuing_authority=payload.issuing_authority,
        jurisdiction_level=payload.jurisdiction_level,
        state_code=payload.state_code,
        trust_tier=payload.trust_tier,
        source_type=payload.source_type,
        base_url=base_url,
        allowed_domains=domains,
        discovery_mode=payload.discovery_mode,
        listing_urls=payload.listing_urls,
        monitoring_interval_minutes=payload.monitoring_interval_minutes,
        max_concurrency=payload.max_concurrency,
        allowed_content_types=payload.allowed_content_types,
        monitoring_status="review_required",
        robots_policy_reviewed_at=payload.robots_policy_reviewed_at,
        terms_review_notes=payload.terms_review_notes,
        is_fictional=payload.is_fictional,
    )

    if payload.initial_scheme_ids:
        source.schemes = [
            _get_scheme(session, scheme_id) for scheme_id in payload.initial_scheme_ids
        ]

    session.add(source)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise RegistryError(
            409, "duplicate_slug", "A source with that slug already exists."
        ) from exc

    record_event(
        session,
        actor_type=principal.actor_type,
        actor_ref=principal.actor_ref,
        action="source.created",
        target_type="source",
        target_id=source.id,
        source_id=source.id,
        changes={"after": _snapshot(source)},
        reason="Source registered; awaiting administrator approval.",
    )
    session.commit()
    return get_source(session, source.id)


def update_source(
    session: Session,
    settings: Settings,
    principal: AdminPrincipal,
    source_id: uuid.UUID,
    payload: SourceUpdate,
) -> Source:
    source = get_source(session, source_id)
    provided = payload.model_dump(exclude_unset=True)
    if not provided:
        raise RegistryError(422, "empty_update", "Provide at least one field to update.")

    domains = list(provided.get("allowed_domains", source.allowed_domains))
    base_url = provided.get("base_url", source.base_url)
    listing_urls = provided.get("listing_urls", source.listing_urls)

    _assert_domains(settings, domains)
    validate_base_url(base_url, domains, settings.source_domain_suffix_list)
    validate_listing_urls(listing_urls, domains, settings.source_domain_suffix_list)

    changed = {key: value for key, value in provided.items() if getattr(source, key) != value}
    if not changed:
        raise RegistryError(422, "no_change", "The submitted values match the current record.")

    before = {key: getattr(source, key) for key in changed}
    for key, value in changed.items():
        setattr(source, key, value)

    if source.monitoring_status == "enabled" and (
        source.robots_policy_reviewed_at is None or not (source.terms_review_notes or "").strip()
    ):
        raise RegistryError(
            409,
            "review_required",
            "Disable the source before removing its robots or terms review record.",
        )

    security_changed = _SECURITY_FIELDS.intersection(changed)
    if security_changed:
        # A new domain or a weaker trust tier invalidates the previous review.
        source.monitoring_status = "review_required"
        source.approved_at = None
        source.approved_by_ref = None
        source.robots_policy_reviewed_at = None

    record_event(
        session,
        actor_type=principal.actor_type,
        actor_ref=principal.actor_ref,
        action="source.updated",
        target_type="source",
        target_id=source.id,
        source_id=source.id,
        changes={"before": before, "after": {key: getattr(source, key) for key in changed}},
        reason=(
            "Security-relevant fields changed; approval reset and review required."
            if security_changed
            else None
        ),
    )
    session.commit()
    return get_source(session, source.id)


def _assert_approvable(source: Source) -> None:
    if source.robots_policy_reviewed_at is None:
        raise RegistryError(
            409,
            "robots_review_missing",
            "Record the robots/terms review date before approving this source.",
        )
    if not (source.terms_review_notes or "").strip():
        raise RegistryError(
            409,
            "terms_review_missing",
            "Record what the published terms allow before approving this source.",
        )


def approve_source(
    session: Session,
    settings: Settings,
    principal: AdminPrincipal,
    source_id: uuid.UUID,
    payload: ApprovalRequest,
) -> Source:
    source = get_source(session, source_id)

    if payload.robots_policy_reviewed_at is not None:
        source.robots_policy_reviewed_at = payload.robots_policy_reviewed_at
    if payload.terms_review_notes is not None:
        source.terms_review_notes = payload.terms_review_notes

    _assert_approvable(source)
    _assert_domains(settings, list(source.allowed_domains))
    validate_base_url(
        source.base_url, list(source.allowed_domains), settings.source_domain_suffix_list
    )

    source.monitoring_status = "enabled"
    source.approved_by_ref = principal.actor_ref
    source.approved_at = _now()

    record_event(
        session,
        actor_type=principal.actor_type,
        actor_ref=principal.actor_ref,
        action="source.approved",
        target_type="source",
        target_id=source.id,
        source_id=source.id,
        changes={"monitoring_status": "enabled", "approved_at": source.approved_at},
        reason=payload.reason,
    )
    session.commit()
    return get_source(session, source.id)


def change_status(
    session: Session,
    principal: AdminPrincipal,
    source_id: uuid.UUID,
    payload: StatusChangeRequest,
) -> Source:
    source = get_source(session, source_id)
    if source.monitoring_status == payload.status:
        raise RegistryError(409, "no_change", "The source already has that status.")

    if payload.status == "enabled":
        if source.approved_at is None:
            raise RegistryError(
                409,
                "approval_required",
                "A source must be approved by an administrator before it can be enabled.",
            )
        _assert_approvable(source)

    previous = source.monitoring_status
    source.monitoring_status = payload.status

    record_event(
        session,
        actor_type=principal.actor_type,
        actor_ref=principal.actor_ref,
        action="source.status_changed",
        target_type="source",
        target_id=source.id,
        source_id=source.id,
        changes={"from": previous, "to": payload.status},
        reason=payload.reason,
    )
    session.commit()
    return get_source(session, source.id)


def record_check_outcome(
    session: Session,
    principal: AdminPrincipal,
    source_id: uuid.UUID,
    payload: CheckOutcomeRequest,
) -> Source:
    source = get_source(session, source_id)
    if source.monitoring_status != "enabled":
        raise RegistryError(
            409,
            "source_not_enabled",
            "Check outcomes are only recorded for enabled sources.",
        )

    if payload.outcome == "failure":
        session.commit()
        return get_source(session, source.id)

    checked_at = payload.checked_at or _now()
    source.last_successful_check_at = checked_at
    previous_hash = source.last_observed_document_sha256
    observed_hash = payload.document_sha256 or previous_hash

    if observed_hash != previous_hash:
        source.last_observed_document_sha256 = observed_hash
        record_event(
            session,
            actor_type=principal.actor_type,
            actor_ref=principal.actor_ref,
            action="source.document_observed",
            target_type="source",
            target_id=source.id,
            source_id=source.id,
            changes={
                "document_sha256": {"from": previous_hash, "to": observed_hash},
                "checked_at": checked_at,
            },
            reason="Successful check with a new document digest.",
        )

    session.commit()
    return get_source(session, source.id)


def link_scheme(
    session: Session,
    principal: AdminPrincipal,
    source_id: uuid.UUID,
    scheme_id: uuid.UUID,
) -> Source:
    source = get_source(session, source_id)
    scheme = _get_scheme(session, scheme_id)

    if scheme not in source.schemes:
        source.schemes.append(scheme)
        record_event(
            session,
            actor_type=principal.actor_type,
            actor_ref=principal.actor_ref,
            action="source.scheme_linked",
            target_type="source",
            target_id=source.id,
            source_id=source.id,
            changes={"scheme_key": scheme.scheme_key, "scheme_id": scheme.id},
        )
        session.commit()

    return get_source(session, source.id)


def unlink_scheme(
    session: Session,
    principal: AdminPrincipal,
    source_id: uuid.UUID,
    scheme_id: uuid.UUID,
) -> None:
    source = get_source(session, source_id)
    scheme = _get_scheme(session, scheme_id)

    if scheme in source.schemes:
        source.schemes.remove(scheme)
        record_event(
            session,
            actor_type=principal.actor_type,
            actor_ref=principal.actor_ref,
            action="source.scheme_unlinked",
            target_type="source",
            target_id=source.id,
            source_id=source.id,
            changes={"scheme_key": scheme.scheme_key, "scheme_id": scheme.id},
        )
        session.commit()


def create_scheme(
    session: Session,
    principal: AdminPrincipal,
    payload: SchemeCreate,
) -> Scheme:
    scheme = Scheme(**payload.model_dump())
    session.add(scheme)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise RegistryError(
            409, "duplicate_scheme_key", "A scheme with that key already exists."
        ) from exc

    record_event(
        session,
        actor_type=principal.actor_type,
        actor_ref=principal.actor_ref,
        action="scheme.created",
        target_type="scheme",
        target_id=scheme.id,
        source_id=None,
        changes={"scheme_key": scheme.scheme_key, "is_fictional": scheme.is_fictional},
    )
    session.commit()
    session.refresh(scheme)
    return scheme


def list_sources(
    session: Session,
    *,
    status: str | None = None,
    source_type: str | None = None,
    trust_tier: str | None = None,
    scheme_key: str | None = None,
    q: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[Source], int]:
    stmt = select(Source).options(selectinload(Source.schemes))
    count_stmt = select(func.count(func.distinct(Source.id)))

    if scheme_key is not None:
        stmt = stmt.join(Source.schemes).where(Scheme.scheme_key == scheme_key)
        count_stmt = count_stmt.join(Source.schemes).where(Scheme.scheme_key == scheme_key)
    if status is not None:
        stmt = stmt.where(Source.monitoring_status == status)
        count_stmt = count_stmt.where(Source.monitoring_status == status)
    if source_type is not None:
        stmt = stmt.where(Source.source_type == source_type)
        count_stmt = count_stmt.where(Source.source_type == source_type)
    if trust_tier is not None:
        stmt = stmt.where(Source.trust_tier == trust_tier)
        count_stmt = count_stmt.where(Source.trust_tier == trust_tier)
    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            Source.name.ilike(pattern)
            | Source.issuing_authority.ilike(pattern)
            | Source.slug.ilike(pattern)
            | Source.base_url.ilike(pattern)
        )
        count_stmt = count_stmt.where(
            Source.name.ilike(pattern)
            | Source.issuing_authority.ilike(pattern)
            | Source.slug.ilike(pattern)
            | Source.base_url.ilike(pattern)
        )

    total = int(session.scalar(count_stmt) or 0)
    items = list(
        session.scalars(stmt.order_by(Source.name, Source.id).limit(limit).offset(offset)).all()
    )
    return items, total


def list_schemes(
    session: Session,
    *,
    review_status: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Scheme], int]:
    conditions = []
    if review_status is not None:
        conditions.append(Scheme.review_status == review_status)
    total = int(session.scalar(select(func.count()).select_from(Scheme).where(*conditions)) or 0)
    items = list(
        session.scalars(
            select(Scheme).where(*conditions).order_by(Scheme.name).limit(limit).offset(offset)
        )
    )
    return items, total


def list_audit_events(
    session: Session, source_id: uuid.UUID, *, limit: int = 100
) -> list[AuditEvent]:
    get_source(session, source_id)
    return list(
        session.scalars(
            select(AuditEvent)
            .where(AuditEvent.source_id == source_id)
            .order_by(AuditEvent.id.desc())
            .limit(limit)
        )
    )
