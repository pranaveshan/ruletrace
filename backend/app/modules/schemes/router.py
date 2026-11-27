"""Applicant-facing scheme directory and saved-scheme endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.db import get_db_session
from app.core.rate_limit import rate_limit
from app.core.security import UserPrincipal, get_current_user
from app.modules.schemes import service
from app.modules.schemes.schemas import (
    SavedSchemeRead,
    SchemeDetail,
    SchemeLevel,
    SchemeListResponse,
    SchemeStatus,
    SchemeSummary,
)

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_db_session)]
CurrentUser = Annotated[UserPrincipal, Depends(get_current_user)]
PortalRateLimit = Annotated[None, Depends(rate_limit("portal", "portal_rate_limit_per_minute"))]


@router.get(
    "/portal/schemes",
    response_model=SchemeListResponse,
    summary="List tracked schemes",
)
def list_schemes(
    session: SessionDep,
    current: CurrentUser,
    _: PortalRateLimit,
    q: Annotated[str | None, Query(max_length=200)] = None,
    level: SchemeLevel | None = None,
    state_code: Annotated[str | None, Query(max_length=8)] = None,
    status_filter: Annotated[SchemeStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> SchemeListResponse:
    return service.list_schemes(
        session,
        current.user_id,
        q=q,
        level=level,
        state_code=state_code,
        status=status_filter,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/portal/schemes/search",
    response_model=SchemeListResponse,
    summary="Search schemes by name, key or administering body",
)
def search_schemes(
    session: SessionDep,
    current: CurrentUser,
    _: PortalRateLimit,
    q: Annotated[str, Query(min_length=2, max_length=200)],
    level: SchemeLevel | None = None,
    state_code: Annotated[str | None, Query(max_length=8)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> SchemeListResponse:
    return service.list_schemes(
        session,
        current.user_id,
        q=q,
        level=level,
        state_code=state_code,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/portal/schemes/{scheme_id}",
    response_model=SchemeDetail,
    summary="Scheme details with document and source counts",
)
def get_scheme(
    scheme_id: uuid.UUID, session: SessionDep, current: CurrentUser, _: PortalRateLimit
) -> SchemeDetail:
    return service.build_detail(
        session, service.get_scheme_or_404(session, scheme_id), current.user_id
    )


@router.post(
    "/portal/schemes/{scheme_id}/save",
    response_model=SchemeSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Save a scheme to the current account",
)
def save_scheme(
    scheme_id: uuid.UUID,
    session: SessionDep,
    current: CurrentUser,
    _: PortalRateLimit,
    response: Response,
) -> SchemeSummary:
    saved, created = service.save_scheme(session, current.user_id, scheme_id)
    if not created:
        response.status_code = status.HTTP_200_OK
    scheme = service.get_scheme_or_404(session, saved.scheme_id)
    return SchemeSummary.model_validate(scheme).model_copy(update={"saved": True})


@router.delete(
    "/portal/schemes/{scheme_id}/save",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a saved scheme",
)
def unsave_scheme(
    scheme_id: uuid.UUID,
    session: SessionDep,
    current: CurrentUser,
    _: PortalRateLimit,
) -> Response:
    service.unsave_scheme(session, current.user_id, scheme_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/portal/saved-schemes",
    response_model=list[SavedSchemeRead],
    summary="Saved schemes for the current account",
)
def list_saved_schemes(
    session: SessionDep, current: CurrentUser, _: PortalRateLimit
) -> list[SavedSchemeRead]:
    return service.list_saved_schemes(session, current.user_id)
