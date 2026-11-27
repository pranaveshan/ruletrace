"""HTTP endpoints for document ingestion and version management.

Administrator-only for the same reason as the registry: documents can include
embargoed notifications, rejection reasons and observed hashes.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.db import get_db_session
from app.core.security import AdminPrincipal, require_admin
from app.modules.ingestion import service
from app.modules.ingestion.dependencies import (
    get_document_store,
    get_extractor,
    get_fetcher,
)
from app.modules.ingestion.extractor import PdfExtractor
from app.modules.ingestion.fetcher import ApprovedFetcher
from app.modules.ingestion.schemas import (
    AttemptListResponse,
    AttemptRead,
    DocumentDetail,
    DocumentListResponse,
    ExtractionRunRead,
    IngestRequest,
    IngestResponse,
    PageRead,
    ReprocessResponse,
    VersionDetail,
)
from app.modules.ingestion.storage import LocalDocumentStore

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_db_session)]
AdminDep = Annotated[AdminPrincipal, Depends(require_admin)]
FetcherDep = Annotated[ApprovedFetcher, Depends(get_fetcher)]
StoreDep = Annotated[LocalDocumentStore, Depends(get_document_store)]
ExtractorDep = Annotated[PdfExtractor, Depends(get_extractor)]


@router.post(
    "/sources/{source_id}/documents",
    response_model=IngestResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Fetch and ingest a document from an approved source",
)
def ingest_document(
    request: Request,
    source_id: uuid.UUID,
    payload: IngestRequest,
    response: Response,
    session: SessionDep,
    principal: AdminDep,
    fetcher: FetcherDep,
    store: StoreDep,
    extractor: ExtractorDep,
) -> IngestResponse:
    result = service.ingest_document(
        session,
        request.app.state.settings,
        principal,
        source_id,
        payload,
        fetcher=fetcher,
        store=store,
        extractor=extractor,
    )
    if result.outcome == "duplicate":
        response.status_code = status.HTTP_200_OK

    return IngestResponse(
        outcome=result.outcome,  # type: ignore[arg-type]
        document=service.build_document_read(session, result.document),
        version=service.build_version_read(session, result.version),
        attempt=AttemptRead.model_validate(result.attempt),
    )


@router.get("/documents", response_model=DocumentListResponse, summary="List documents")
def list_documents(
    session: SessionDep,
    _: AdminDep,
    source_id: uuid.UUID | None = None,
    doc_type: Annotated[str | None, Query(max_length=30)] = None,
    scheme_key: Annotated[str | None, Query(max_length=80)] = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> DocumentListResponse:
    documents, total, versions_by_document = service.list_documents(
        session,
        source_id=source_id,
        doc_type=doc_type,
        scheme_key=scheme_key,
        q=q,
        limit=limit,
        offset=offset,
    )
    return service.build_document_list(
        session,
        documents,
        versions_by_document,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/documents/{document_id}", response_model=DocumentDetail, summary="Document with versions"
)
def get_document(document_id: uuid.UUID, session: SessionDep, _: AdminDep) -> DocumentDetail:
    document = service.get_document_or_404(session, document_id)
    return service.build_document_detail(session, document)


@router.get(
    "/document-versions/{version_id}",
    response_model=VersionDetail,
    summary="Version detail with extraction runs",
)
def get_version(version_id: uuid.UUID, session: SessionDep, _: AdminDep) -> VersionDetail:
    version = service.get_version_or_404(session, version_id)
    return service.build_version_detail(session, version)


@router.get(
    "/document-versions/{version_id}/pages/{page_no}",
    response_model=PageRead,
    summary="Page text for a version",
)
def get_page(
    version_id: uuid.UUID,
    page_no: int,
    session: SessionDep,
    _: AdminDep,
    extraction_run_id: uuid.UUID | None = None,
) -> PageRead:
    return service.get_page(session, version_id, page_no, extraction_run_id)


@router.post(
    "/document-versions/{version_id}/reprocess",
    response_model=ReprocessResponse,
    summary="Re-extract text from the stored artifact",
)
def reprocess_version(
    request: Request,
    version_id: uuid.UUID,
    session: SessionDep,
    principal: AdminDep,
    store: StoreDep,
    extractor: ExtractorDep,
) -> ReprocessResponse:
    result = service.reprocess_version(
        session,
        request.app.state.settings,
        principal,
        version_id,
        store=store,
        extractor=extractor,
    )
    return ReprocessResponse(
        outcome=result.outcome,  # type: ignore[arg-type]
        version=service.build_version_read(session, result.version),
        run=ExtractionRunRead.model_validate(result.run),
    )


@router.get(
    "/ingestion-attempts",
    response_model=AttemptListResponse,
    summary="Ingestion attempts including rejections and failures",
)
def list_ingestion_attempts(
    session: SessionDep,
    _: AdminDep,
    source_id: uuid.UUID | None = None,
    document_id: uuid.UUID | None = None,
    outcome: Annotated[str | None, Query(max_length=30)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> AttemptListResponse:
    attempts, total = service.list_attempts(
        session,
        source_id=source_id,
        document_id=document_id,
        outcome=outcome,
        limit=limit,
        offset=offset,
    )
    return AttemptListResponse(
        items=[AttemptRead.model_validate(attempt) for attempt in attempts],
        total=total,
        limit=limit,
        offset=offset,
    )
