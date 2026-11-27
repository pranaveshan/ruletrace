"""Administrator-only audit-log endpoints.

The bootstrap administrator token and users with the ``admin`` role may read
these. Ordinary applicant sessions receive 403.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db_session
from app.core.security import AdminPrincipal, require_admin
from app.modules.admin import service
from app.modules.admin.schemas import AuditEventListResponse, AuditEventRead

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_db_session)]
AdminDep = Annotated[AdminPrincipal, Depends(require_admin)]


@router.get(
    "/admin/audit-events",
    response_model=AuditEventListResponse,
    summary="Search the append-only audit log",
)
def list_audit_events(
    session: SessionDep,
    _: AdminDep,
    action: Annotated[str | None, Query(max_length=60)] = None,
    actor_ref: Annotated[str | None, Query(max_length=120)] = None,
    target_type: Annotated[str | None, Query(max_length=30)] = None,
    target_id: uuid.UUID | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> AuditEventListResponse:
    items, total = service.list_audit_events(
        session,
        action=action,
        actor_ref=actor_ref,
        target_type=target_type,
        target_id=target_id,
        since=since,
        until=until,
        limit=limit,
        offset=offset,
    )
    return AuditEventListResponse(
        items=[AuditEventRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/admin/audit-events/{event_id}",
    response_model=AuditEventRead,
    summary="Read a single audit event",
)
def get_audit_event(event_id: int, session: SessionDep, _: AdminDep) -> AuditEventRead:
    return AuditEventRead.model_validate(service.get_audit_event_or_404(session, event_id))
