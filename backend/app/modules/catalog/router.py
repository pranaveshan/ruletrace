"""Read-only endpoints for approved sources, documents, rules and changes."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db_session
from app.core.rate_limit import rate_limit
from app.core.security import UserPrincipal, get_current_user
from app.modules.catalog import service
from app.modules.catalog.schemas import (
    DocumentDetail,
    DocumentListResponse,
    EvidenceRead,
    RuleChangeListResponse,
    RuleChangeRead,
    RuleDetail,
    RuleListResponse,
    SourceDetail,
    SourceListResponse,
    TrustTier,
    VersionRead,
    VersionSummary,
)

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_db_session)]
CurrentUser = Annotated[UserPrincipal, Depends(get_current_user)]
PortalRateLimit = Annotated[None, Depends(rate_limit("portal", "portal_rate_limit_per_minute"))]


@router.get(
    "/portal/sources",
    response_model=SourceListResponse,
    summary="List approved sources",
)
def list_sources(
    session: SessionDep,
    _: CurrentUser,
    __: PortalRateLimit,
    q: Annotated[str | None, Query(max_length=200)] = None,
    trust_tier: TrustTier | None = None,
    jurisdiction_level: Annotated[str | None, Query(max_length=20)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> SourceListResponse:
    return service.list_sources(
        session,
        q=q,
        trust_tier=trust_tier,
        jurisdiction_level=jurisdiction_level,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/portal/sources/{source_id}",
    response_model=SourceDetail,
    summary="Approved source details",
)
def get_source(
    source_id: uuid.UUID, session: SessionDep, _: CurrentUser, __: PortalRateLimit
) -> SourceDetail:
    return service.build_source_detail(service.get_source_or_404(session, source_id))


@router.get(
    "/portal/documents",
    response_model=DocumentListResponse,
    summary="List documents from approved sources",
)
def list_documents(
    session: SessionDep,
    _: CurrentUser,
    __: PortalRateLimit,
    q: Annotated[str | None, Query(max_length=200)] = None,
    scheme_key: Annotated[str | None, Query(max_length=80)] = None,
    doc_type: Annotated[str | None, Query(max_length=30)] = None,
    source_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> DocumentListResponse:
    return service.list_documents(
        session,
        q=q,
        scheme_key=scheme_key,
        doc_type=doc_type,
        source_id=source_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/portal/documents/{document_id}",
    response_model=DocumentDetail,
    summary="Document metadata and its versions",
)
def get_document(
    document_id: uuid.UUID, session: SessionDep, _: CurrentUser, __: PortalRateLimit
) -> DocumentDetail:
    return service.build_document_detail(session, service.get_document_or_404(session, document_id))


@router.get(
    "/portal/documents/{document_id}/versions",
    response_model=list[VersionSummary],
    summary="List document versions",
)
def list_versions(
    document_id: uuid.UUID, session: SessionDep, _: CurrentUser, __: PortalRateLimit
) -> list[VersionSummary]:
    return service.list_versions(session, document_id)


@router.get(
    "/portal/document-versions/{version_id}",
    response_model=VersionRead,
    summary="Version metadata",
)
def get_version(
    version_id: uuid.UUID, session: SessionDep, _: CurrentUser, __: PortalRateLimit
) -> VersionRead:
    return service.build_version_read(service.get_version_or_404(session, version_id))


@router.get(
    "/portal/document-versions/{version_id}/evidence",
    response_model=list[EvidenceRead],
    summary="Permitted evidence spans for verified rules in a version",
)
def version_evidence(
    version_id: uuid.UUID,
    session: SessionDep,
    _: CurrentUser,
    __: PortalRateLimit,
    rule_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> list[EvidenceRead]:
    return service.evidence_for_version(
        session, version_id, rule_id=rule_id, limit=limit, offset=offset
    )


@router.get(
    "/portal/rules",
    response_model=RuleListResponse,
    summary="List verified extracted rules",
)
def list_rules(
    session: SessionDep,
    _: CurrentUser,
    __: PortalRateLimit,
    document_id: uuid.UUID | None = None,
    version_id: uuid.UUID | None = None,
    scheme_key: Annotated[str | None, Query(max_length=80)] = None,
    category: Annotated[str | None, Query(max_length=40)] = None,
    concept_key: Annotated[str | None, Query(max_length=80)] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> RuleListResponse:
    return service.list_rules(
        session,
        document_id=document_id,
        version_id=version_id,
        scheme_key=scheme_key,
        category=category,
        concept_key=concept_key,
        q=q,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/portal/rules/{rule_id}",
    response_model=RuleDetail,
    summary="Verified rule with evidence spans",
)
def get_rule(
    rule_id: uuid.UUID, session: SessionDep, _: CurrentUser, __: PortalRateLimit
) -> RuleDetail:
    return service.build_rule_detail(session, service.get_rule_or_404(session, rule_id))


@router.get(
    "/portal/rules/{rule_id}/evidence",
    response_model=list[EvidenceRead],
    summary="Evidence spans for a verified rule",
)
def rule_evidence(
    rule_id: uuid.UUID, session: SessionDep, _: CurrentUser, __: PortalRateLimit
) -> list[EvidenceRead]:
    service.get_rule_or_404(session, rule_id)
    return service.evidence_for_rule(session, rule_id)


@router.get(
    "/portal/rule-changes/{change_id}",
    response_model=RuleChangeRead,
    summary="Verified rule change with source and version context",
)
def get_rule_change(
    change_id: uuid.UUID, session: SessionDep, _: CurrentUser, __: PortalRateLimit
) -> RuleChangeRead:
    return service.build_change_read(session, service.get_change_or_404(session, change_id))


@router.get(
    "/portal/rule-changes",
    response_model=RuleChangeListResponse,
    summary="List verified rule changes",
)
def list_rule_changes(
    session: SessionDep,
    _: CurrentUser,
    __: PortalRateLimit,
    document_id: uuid.UUID | None = None,
    scheme_key: Annotated[str | None, Query(max_length=80)] = None,
    concept_key: Annotated[str | None, Query(max_length=80)] = None,
    direction: Annotated[str | None, Query(max_length=20)] = None,
    change_type: Annotated[str | None, Query(max_length=40)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> RuleChangeListResponse:
    return service.list_rule_changes(
        session,
        document_id=document_id,
        scheme_key=scheme_key,
        concept_key=concept_key,
        direction=direction,
        change_type=change_type,
        limit=limit,
        offset=offset,
    )
