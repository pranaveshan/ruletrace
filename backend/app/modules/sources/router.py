"""HTTP endpoints for the official source registry.

All endpoints are administrator-only. The registry contains disabled sources,
review notes, and observed document digests; a public source directory must go
through the publication gate instead of exposing this view directly.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.db import get_db_session
from app.core.security import AdminPrincipal, require_admin
from app.modules.audit.service import verify_chain
from app.modules.sources import service
from app.modules.sources.schemas import (
    ApprovalRequest,
    AuditEventRead,
    AuditVerifyResponse,
    CheckOutcomeRequest,
    LinkSchemeRequest,
    MonitoringStatus,
    SchemeCreate,
    SchemeListResponse,
    SchemeRead,
    SchemeReviewStatus,
    SourceCreate,
    SourceListResponse,
    SourceRead,
    SourceUpdate,
    StatusChangeRequest,
)

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_db_session)]
AdminDep = Annotated[AdminPrincipal, Depends(require_admin)]


@router.get("/sources", response_model=SourceListResponse, summary="List registered sources")
def list_sources(
    session: SessionDep,
    _: AdminDep,
    status_filter: Annotated[MonitoringStatus | None, Query(alias="status")] = None,
    source_type: Annotated[str | None, Query(max_length=32)] = None,
    trust_tier: Annotated[str | None, Query(max_length=2)] = None,
    scheme_key: Annotated[str | None, Query(max_length=80)] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> SourceListResponse:
    items, total = service.list_sources(
        session,
        status=status_filter,
        source_type=source_type,
        trust_tier=trust_tier,
        scheme_key=scheme_key,
        q=q,
        limit=limit,
        offset=offset,
    )
    return SourceListResponse(
        items=[SourceRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/sources",
    response_model=SourceRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a source for review",
)
def create_source(
    request: Request,
    payload: SourceCreate,
    session: SessionDep,
    principal: AdminDep,
) -> SourceRead:
    source = service.create_source(session, request.app.state.settings, principal, payload)
    return SourceRead.model_validate(source)


@router.get("/sources/{source_id}", response_model=SourceRead, summary="Get a source")
def get_source(source_id: uuid.UUID, session: SessionDep, _: AdminDep) -> SourceRead:
    return SourceRead.model_validate(service.get_source(session, source_id))


@router.patch("/sources/{source_id}", response_model=SourceRead, summary="Edit a source")
def update_source(
    request: Request,
    source_id: uuid.UUID,
    payload: SourceUpdate,
    session: SessionDep,
    principal: AdminDep,
) -> SourceRead:
    source = service.update_source(
        session, request.app.state.settings, principal, source_id, payload
    )
    return SourceRead.model_validate(source)


@router.post(
    "/sources/{source_id}/approve",
    response_model=SourceRead,
    summary="Approve a source and enable monitoring",
)
def approve_source(
    request: Request,
    source_id: uuid.UUID,
    payload: ApprovalRequest,
    session: SessionDep,
    principal: AdminDep,
) -> SourceRead:
    source = service.approve_source(
        session, request.app.state.settings, principal, source_id, payload
    )
    return SourceRead.model_validate(source)


@router.post(
    "/sources/{source_id}/status",
    response_model=SourceRead,
    summary="Change monitoring status",
)
def change_status(
    source_id: uuid.UUID,
    payload: StatusChangeRequest,
    session: SessionDep,
    principal: AdminDep,
) -> SourceRead:
    source = service.change_status(session, principal, source_id, payload)
    return SourceRead.model_validate(source)


@router.post(
    "/sources/{source_id}/check-outcomes",
    response_model=SourceRead,
    summary="Record a monitoring check outcome",
)
def record_check_outcome(
    source_id: uuid.UUID,
    payload: CheckOutcomeRequest,
    session: SessionDep,
    principal: AdminDep,
) -> SourceRead:
    source = service.record_check_outcome(session, principal, source_id, payload)
    return SourceRead.model_validate(source)


@router.get(
    "/sources/{source_id}/audit",
    response_model=list[AuditEventRead],
    summary="Audit trail for a source",
)
def source_audit(
    source_id: uuid.UUID,
    session: SessionDep,
    _: AdminDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[AuditEventRead]:
    events = service.list_audit_events(session, source_id, limit=limit)
    return [AuditEventRead.model_validate(event) for event in events]


@router.post(
    "/sources/{source_id}/schemes",
    response_model=SourceRead,
    summary="Associate a scheme with a source",
)
def link_scheme(
    source_id: uuid.UUID,
    payload: LinkSchemeRequest,
    session: SessionDep,
    principal: AdminDep,
) -> SourceRead:
    source = service.link_scheme(session, principal, source_id, payload.scheme_id)
    return SourceRead.model_validate(source)


@router.delete(
    "/sources/{source_id}/schemes/{scheme_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a scheme association",
)
def unlink_scheme(
    source_id: uuid.UUID,
    scheme_id: uuid.UUID,
    session: SessionDep,
    principal: AdminDep,
) -> Response:
    service.unlink_scheme(session, principal, source_id, scheme_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/schemes", response_model=SchemeListResponse, summary="List schemes")
def list_schemes(
    session: SessionDep,
    _: AdminDep,
    review_status: SchemeReviewStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> SchemeListResponse:
    items, total = service.list_schemes(
        session, review_status=review_status, limit=limit, offset=offset
    )
    return SchemeListResponse(
        items=[SchemeRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/schemes",
    response_model=SchemeRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a scheme",
)
def create_scheme(
    payload: SchemeCreate,
    session: SessionDep,
    principal: AdminDep,
) -> SchemeRead:
    scheme = service.create_scheme(session, principal, payload)
    return SchemeRead.model_validate(scheme)


@router.get(
    "/audit/verify",
    response_model=AuditVerifyResponse,
    summary="Verify the audit hash chain",
)
def audit_verify(session: SessionDep, _: AdminDep) -> AuditVerifyResponse:
    valid, checked, first_invalid_id = verify_chain(session)
    return AuditVerifyResponse(valid=valid, checked=checked, first_invalid_id=first_invalid_id)
