"""Audit trail writing and hash-chain verification."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import RegistryError
from app.models.audit import AuditEvent, compute_event_hash, normalize_timestamp

# Advisory lock key for serialising audit appends on PostgreSQL.
_AUDIT_LOCK_KEY = 8_224_100_001


def to_jsonable(value: Any) -> Any:
    """Convert domain values into JSON-safe primitives for storage and hashing."""
    if isinstance(value, dict):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [to_jsonable(item) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def record_event(
    session: Session,
    *,
    actor_type: str,
    actor_ref: str,
    action: str,
    target_type: str,
    target_id: uuid.UUID | None = None,
    source_id: uuid.UUID | None = None,
    changes: dict[str, Any] | None = None,
    reason: str | None = None,
    request_id: str | None = None,
) -> AuditEvent:
    """Append an event to the hash chain.

    PostgreSQL takes a transaction-scoped advisory lock so concurrent writers read
    the same head serially. The unique ``prev_hash`` constraint is the backstop:
    a fork cannot commit.
    """
    bind = session.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _AUDIT_LOCK_KEY})

    last = session.scalars(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(1)).first()
    prev_hash = last.event_hash if last is not None else None
    occurred_at = datetime.now(UTC)
    safe_changes = to_jsonable(changes or {})

    event = AuditEvent(
        occurred_at=occurred_at,
        actor_type=actor_type,
        actor_ref=actor_ref,
        action=action,
        target_type=target_type,
        target_id=target_id,
        source_id=source_id,
        changes=safe_changes,
        reason=reason,
        request_id=request_id,
        prev_hash=prev_hash,
        event_hash=compute_event_hash(
            prev_hash=prev_hash,
            occurred_at=occurred_at,
            actor_type=actor_type,
            actor_ref=actor_ref,
            action=action,
            target_type=target_type,
            target_id=target_id,
            source_id=source_id,
            changes=safe_changes,
            reason=reason,
            request_id=request_id,
        ),
    )
    session.add(event)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise RegistryError(
            409,
            "audit_chain_conflict",
            "Another audit entry was written concurrently; retry the request.",
        ) from exc
    return event


def verify_chain(session: Session) -> tuple[bool, int, int | None]:
    """Recompute the whole chain. Returns ``(valid, checked, first_invalid_id)``."""
    events = list(session.scalars(select(AuditEvent).order_by(AuditEvent.id)))
    previous: str | None = None

    for event in events:
        if event.prev_hash != previous:
            return False, len(events), event.id
        expected = compute_event_hash(
            prev_hash=event.prev_hash,
            occurred_at=event.occurred_at,
            actor_type=event.actor_type,
            actor_ref=event.actor_ref,
            action=event.action,
            target_type=event.target_type,
            target_id=event.target_id,
            source_id=event.source_id,
            changes=event.changes,
            reason=event.reason,
            request_id=event.request_id,
        )
        if expected != event.event_hash:
            return False, len(events), event.id
        previous = event.event_hash

    return True, len(events), None


def describe_timestamp(value: datetime) -> str:
    """Exposed for tests that assert canonical timestamps."""
    return normalize_timestamp(value)
