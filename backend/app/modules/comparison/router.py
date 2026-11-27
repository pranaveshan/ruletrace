"""Administrator-only rule-version comparison endpoints."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.db import get_db_session
from app.core.security import AdminPrincipal, require_admin
from app.modules.comparison import service
from app.modules.comparison.schemas import (
    ChangeReviewRequest,
    ComparisonRequest,
    RuleChangeRead,
    RuleChangeSetListResponse,
    RuleChangeSetRead,
    RuleChangeSetSummary,
)

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_db_session)]
AdminDep = Annotated[AdminPrincipal, Depends(require_admin)]


@router.post(
    "/rule-comparisons",
    response_model=RuleChangeSetRead,
    status_code=status.HTTP_201_CREATED,
    summary="Compare structured rules from two versions of the same document",
)
def compare_versions(
    request: Request,
    response: Response,
    payload: ComparisonRequest,
    session: SessionDep,
    principal: AdminDep,
) -> RuleChangeSetRead:
    change_set, created = service.compare_versions(
        session,
        request.app.state.settings,
        principal,
        payload.from_version_id,
        payload.to_version_id,
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    return service.build_change_set_read(session, change_set)


@router.get(
    "/rule-comparisons",
    response_model=RuleChangeSetListResponse,
    summary="List comparison sets",
)
def list_comparisons(
    session: SessionDep,
    _: AdminDep,
    document_id: uuid.UUID | None = None,
    status_filter: Annotated[str | None, Query(alias="status", max_length=20)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> RuleChangeSetListResponse:
    items, total = service.list_change_sets(
        session, document_id=document_id, status=status_filter, limit=limit, offset=offset
    )
    return RuleChangeSetListResponse(
        items=[RuleChangeSetSummary.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/rule-comparisons/{change_set_id}",
    response_model=RuleChangeSetRead,
    summary="Comparison detail with typed change records and both evidence sides",
)
def get_comparison(change_set_id: uuid.UUID, session: SessionDep, _: AdminDep) -> RuleChangeSetRead:
    change_set = service.get_change_set_or_404(session, change_set_id)
    return service.build_change_set_read(session, change_set)


@router.patch(
    "/rule-changes/{change_id}",
    response_model=RuleChangeRead,
    summary="Confirm, correct or reject a flagged comparison",
)
def review_change(
    change_id: uuid.UUID,
    payload: ChangeReviewRequest,
    session: SessionDep,
    principal: AdminDep,
) -> RuleChangeRead:
    change = service.review_change(session, principal, change_id, payload)
    return RuleChangeRead.model_validate(change)
