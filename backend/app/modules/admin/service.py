"""Administrator audit-log queries."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import RegistryError
from app.models.audit import AuditEvent


def list_audit_events(
    session: Session,
    *,
    action: str | None = None,
    actor_ref: str | None = None,
    target_type: str | None = None,
    target_id: uuid.UUID | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AuditEvent], int]:
    conditions = []
    if action is not None:
        conditions.append(AuditEvent.action == action)
    if actor_ref is not None:
        conditions.append(AuditEvent.actor_ref == actor_ref)
    if target_type is not None:
        conditions.append(AuditEvent.target_type == target_type)
    if target_id is not None:
        conditions.append(AuditEvent.target_id == target_id)
    if since is not None:
        conditions.append(AuditEvent.occurred_at >= since)
    if until is not None:
        conditions.append(AuditEvent.occurred_at <= until)

    stmt = select(AuditEvent)
    count_stmt = select(func.count()).select_from(AuditEvent)
    for condition in conditions:
        stmt = stmt.where(condition)
        count_stmt = count_stmt.where(condition)
    total = int(session.scalar(count_stmt) or 0)
    items = list(session.scalars(stmt.order_by(AuditEvent.id.desc()).limit(limit).offset(offset)))
    return items, total


def get_audit_event_or_404(session: Session, event_id: int) -> AuditEvent:
    event = session.get(AuditEvent, event_id)
    if event is None:
        raise RegistryError(404, "audit_event_not_found", "No audit event exists with that id.")
    return event
