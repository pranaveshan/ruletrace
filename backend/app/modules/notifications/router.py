"""Per-user notification endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db_session
from app.core.rate_limit import rate_limit
from app.core.security import UserPrincipal, get_current_user
from app.modules.notifications import service
from app.modules.notifications.schemas import (
    NotificationListResponse,
    NotificationRead,
    ReadAllResponse,
)

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_db_session)]
CurrentUser = Annotated[UserPrincipal, Depends(get_current_user)]
PortalRateLimit = Annotated[None, Depends(rate_limit("portal", "portal_rate_limit_per_minute"))]


@router.get(
    "/notifications",
    response_model=NotificationListResponse,
    summary="List the current user's notifications",
)
def list_notifications(
    session: SessionDep,
    current: CurrentUser,
    _: PortalRateLimit,
    unread_only: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> NotificationListResponse:
    items, total, unread_count = service.list_notifications(
        session, current.user_id, unread_only=unread_only, limit=limit, offset=offset
    )
    return NotificationListResponse(
        items=[NotificationRead.model_validate(item) for item in items],
        total=total,
        unread_count=unread_count,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/notifications/read-all",
    response_model=ReadAllResponse,
    summary="Mark all notifications as read",
)
def mark_all_read(session: SessionDep, current: CurrentUser, _: PortalRateLimit) -> ReadAllResponse:
    return ReadAllResponse(updated=service.mark_all_read(session, current.user_id))


@router.post(
    "/notifications/{notification_id}/read",
    response_model=NotificationRead,
    summary="Mark one notification as read",
)
def mark_read(
    notification_id: uuid.UUID,
    session: SessionDep,
    current: CurrentUser,
    _: PortalRateLimit,
) -> NotificationRead:
    return NotificationRead.model_validate(
        service.mark_read(session, current.user_id, notification_id)
    )
