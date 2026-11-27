"""Scheme review decisions.

A scheme decision is the only place where ``scheme.review_status`` changes. The
service keeps the whole decision in one transaction: a conditional UPDATE (so a
concurrent reviewer cannot silently overwrite a decision), the audit append that
preserves history, and a single commit. Any failure rolls the transaction back,
so a decision is either fully persisted or not recorded at all.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.errors import RegistryError
from app.core.security import AdminPrincipal
from app.models.audit import AuditEvent
from app.models.scheme import Scheme
from app.modules.audit.service import record_event
from app.modules.review.schemas import SchemeReviewRequest

REVIEW_ACTIONS = ("scheme.approved", "scheme.overturned")


def get_scheme(session: Session, scheme_id: uuid.UUID) -> Scheme:
    scheme = session.get(Scheme, scheme_id)
    if scheme is None:
        raise RegistryError(404, "scheme_not_found", "No scheme exists with that id.")
    return scheme


def _target_status(scheme: Scheme, decision: str) -> str:
    current = scheme.review_status
    if decision == "approve":
        if current == "approved":
            raise RegistryError(
                409,
                "already_approved",
                "This scheme is already approved; there is no pending decision to record.",
            )
        return "approved"
    if current != "approved":
        raise RegistryError(
            409,
            "invalid_review_transition",
            "Only an approved scheme can be overturned; this scheme is "
            f"{current.replace('_', ' ')}.",
        )
    return "overturned"


def review_scheme(
    session: Session,
    principal: AdminPrincipal,
    scheme_id: uuid.UUID,
    payload: SchemeReviewRequest,
) -> tuple[Scheme, AuditEvent]:
    scheme = get_scheme(session, scheme_id)
    current = scheme.review_status

    if payload.expected_review_status is not None and payload.expected_review_status != current:
        raise RegistryError(
            409,
            "review_conflict",
            "The scheme's review status changed while you were deciding. "
            "Reload the queue and review the current status.",
        )

    new_status = _target_status(scheme, payload.decision)
    occurred_at = datetime.now(UTC)

    try:
        # Compare-and-set: the row only moves if it is still in the status this
        # decision was made against, even if another reviewer committed first.
        result = session.execute(
            update(Scheme)
            .where(Scheme.id == scheme_id, Scheme.review_status == current)
            .values(
                review_status=new_status,
                previous_review_status=current,
                review_note=payload.reason,
                reviewed_by_ref=principal.actor_ref,
                reviewed_at=occurred_at,
            )
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            raise RegistryError(
                409,
                "review_conflict",
                "Another reviewer already decided this scheme. Reload the queue and try again.",
            )

        event = record_event(
            session,
            actor_type=principal.actor_type,
            actor_ref=principal.actor_ref,
            action=f"scheme.{new_status}",
            target_type="scheme",
            target_id=scheme_id,
            changes={
                "scheme_key": scheme.scheme_key,
                "decision": payload.decision,
                "from_review_status": current,
                "to_review_status": new_status,
                "previous_review_status": current,
            },
            reason=payload.reason,
        )
        session.commit()
    except Exception:
        session.rollback()
        raise

    session.expire(scheme)
    session.refresh(scheme)
    return scheme, event


def list_decisions(
    session: Session, scheme_id: uuid.UUID, *, limit: int = 50
) -> tuple[Scheme, list[AuditEvent]]:
    scheme = get_scheme(session, scheme_id)
    events = list(
        session.scalars(
            select(AuditEvent)
            .where(
                AuditEvent.target_type == "scheme",
                AuditEvent.target_id == scheme_id,
                AuditEvent.action.in_(REVIEW_ACTIONS),
            )
            .order_by(AuditEvent.id.desc())
            .limit(limit)
        )
    )
    return scheme, events
