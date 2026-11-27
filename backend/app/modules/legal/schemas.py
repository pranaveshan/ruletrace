"""Request and response schemas for legal documents, consent and data rights."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

VersionString = Annotated[str, Field(min_length=1, max_length=40)]


class LegalDocumentRead(BaseModel):
    document: str
    version: str
    path: str
    last_updated: str


class LegalDocumentsResponse(BaseModel):
    documents: list[LegalDocumentRead]
    terms_of_service_version: str
    privacy_policy_version: str


class AcceptanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    terms_of_service_version: VersionString
    privacy_policy_version: VersionString


class AcceptanceRecordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    document: str
    document_version: str
    source: str
    accepted_at: datetime


class AcceptanceStatusResponse(BaseModel):
    up_to_date: bool
    current_versions: dict[str, str]
    missing_documents: list[str]
    accepted: list[AcceptanceRecordRead]


class AccountSummary(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str | None
    role: str
    created_at: datetime


class DataExportResponse(BaseModel):
    format_version: str
    exported_at: datetime
    account: AccountSummary
    saved_schemes: list[dict[str, Any]]
    notifications: list[dict[str, Any]]
    applicant_profiles: list[dict[str, Any]]
    impact_assessments: list[dict[str, Any]]
    legal_acceptances: list[AcceptanceRecordRead]
    browser_storage_note: str


class DeletionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: Annotated[str, Field(min_length=1, max_length=128)]
    confirm: Literal["DELETE"]


class DeletionResponse(BaseModel):
    deleted: bool
    removed: dict[str, int]
    retained: list[str]
