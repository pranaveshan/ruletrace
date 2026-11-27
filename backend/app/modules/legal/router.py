"""Legal documents, acceptance, data export and account deletion endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.db import get_db_session
from app.core.rate_limit import rate_limit
from app.core.security import UserPrincipal, get_current_user
from app.modules.legal import service
from app.modules.legal.documents import LEGAL_DOCUMENTS, current_versions
from app.modules.legal.schemas import (
    AcceptanceRecordRead,
    AcceptanceRequest,
    AcceptanceStatusResponse,
    DataExportResponse,
    DeletionRequest,
    DeletionResponse,
    LegalDocumentRead,
    LegalDocumentsResponse,
)

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_db_session)]
CurrentUser = Annotated[UserPrincipal, Depends(get_current_user)]
PortalRateLimit = Annotated[None, Depends(rate_limit("portal", "portal_rate_limit_per_minute"))]


@router.get(
    "/legal/documents",
    response_model=LegalDocumentsResponse,
    summary="Current legal document versions",
)
def legal_documents() -> LegalDocumentsResponse:
    versions = current_versions()
    return LegalDocumentsResponse(
        documents=[
            LegalDocumentRead(
                document=document,
                version=meta["version"],
                path=meta["path"],
                last_updated=meta["last_updated"],
            )
            for document, meta in LEGAL_DOCUMENTS.items()
        ],
        terms_of_service_version=versions["terms_of_service"],
        privacy_policy_version=versions["privacy_policy"],
    )


@router.get(
    "/legal/acceptance",
    response_model=AcceptanceStatusResponse,
    summary="Legal acceptance status for the current account",
)
def acceptance(session: SessionDep, current: CurrentUser) -> AcceptanceStatusResponse:
    up_to_date, rows, missing = service.acceptance_status(session, current.user_id)
    return AcceptanceStatusResponse(
        up_to_date=up_to_date,
        current_versions=current_versions(),
        missing_documents=missing,
        accepted=[AcceptanceRecordRead.model_validate(row) for row in rows],
    )


@router.post(
    "/legal/acceptance",
    response_model=AcceptanceStatusResponse,
    summary="Accept the current legal documents",
)
def accept(
    payload: AcceptanceRequest,
    session: SessionDep,
    current: CurrentUser,
    _: PortalRateLimit,
) -> AcceptanceStatusResponse:
    up_to_date, rows, missing = service.accept_current(session, current, payload)
    return AcceptanceStatusResponse(
        up_to_date=up_to_date,
        current_versions=current_versions(),
        missing_documents=missing,
        accepted=[AcceptanceRecordRead.model_validate(row) for row in rows],
    )


@router.get(
    "/me/export",
    response_model=DataExportResponse,
    summary="Download the current account's personal data",
)
def export_my_data(session: SessionDep, current: CurrentUser, _: PortalRateLimit) -> Response:
    payload = service.export_user_data(session, current)
    return JSONResponse(
        content=jsonable_encoder(payload),
        media_type="application/json",
        headers={
            "Content-Disposition": 'attachment; filename="ruletrace-data-export.json"',
            "Cache-Control": "no-store",
        },
    )


@router.post(
    "/me/deletion",
    response_model=DeletionResponse,
    summary="Delete the current account and its derived data",
)
def delete_my_account(
    payload: DeletionRequest,
    session: SessionDep,
    current: CurrentUser,
    _: PortalRateLimit,
) -> DeletionResponse:
    result = service.delete_account(session, current, payload)
    return DeletionResponse(**result)
