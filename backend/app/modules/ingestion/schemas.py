"""Request and response schemas for document ingestion."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

DocType = Literal[
    "notification",
    "guideline",
    "corrigendum",
    "amendment",
    "faq",
    "form",
    "circular",
    "order",
    "other",
]
VersionStatus = Literal["pending", "extracted", "ocr_required", "extraction_failed"]
Outcome = Literal[
    "created",
    "duplicate",
    "rejected",
    "fetch_failed",
    "extraction_failed",
    "storage_error",
]


class IngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=10, max_length=2000)
    title: str | None = Field(default=None, min_length=3, max_length=500)
    document_slug: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9-]{2,159}$")
    doc_type: DocType = "notification"
    scheme_key: str | None = Field(default=None, max_length=80)
    published_at: date | None = None
    is_fictional: bool = False


class VersionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    version_no: int
    status: str
    content_sha256: str
    content_length: int
    retrieved_at: datetime
    published_at: date | None
    published_at_source: str
    page_count: int
    ocr_page_count: int
    is_current: bool


class DocumentRead(BaseModel):
    id: uuid.UUID
    source_id: uuid.UUID
    scheme_id: uuid.UUID | None
    scheme_key: str | None
    slug: str
    title: str
    title_source: str
    canonical_url: str
    doc_type: str
    is_fictional: bool
    created_at: datetime
    updated_at: datetime
    version_count: int
    current_version: VersionSummary | None


class DocumentListResponse(BaseModel):
    items: list[DocumentRead]
    total: int
    limit: int
    offset: int


class DocumentDetail(DocumentRead):
    versions: list[VersionSummary]


class ArtifactRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    storage_key: str
    sha256: str
    size_bytes: int
    content_type: str


class VersionRead(VersionSummary):
    model_config = ConfigDict(from_attributes=True)

    document_id: uuid.UUID
    source_url: str
    final_url: str
    http_status: int
    http_etag: str | None
    http_last_modified: str | None
    content_type: str
    extraction_error_code: str | None
    extraction_error_detail: str | None
    pdf_metadata: dict[str, Any]
    pipeline_version: str
    latest_extraction_run_id: uuid.UUID | None
    supersedes_version_id: uuid.UUID | None
    artifacts: list[ArtifactRead] = Field(default_factory=list)


class ExtractionRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: str
    pipeline_version: str
    started_at: datetime
    finished_at: datetime | None
    page_count: int
    ocr_page_count: int
    error_code: str | None
    error_detail: str | None


class VersionDetail(VersionRead):
    extraction_runs: list[ExtractionRunRead] = Field(default_factory=list)


class PageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    version_id: uuid.UUID
    extraction_run_id: uuid.UUID
    page_no: int
    text: str
    char_count: int
    is_scanned: bool
    extraction_method: str


class AttemptRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_id: uuid.UUID
    document_id: uuid.UUID | None
    version_id: uuid.UUID | None
    requested_url: str
    final_url: str | None
    outcome: str
    http_status: int | None
    bytes_received: int | None
    content_type: str | None
    sha256: str | None
    error_code: str | None
    error_detail: str | None
    attempt_count: int
    started_at: datetime
    finished_at: datetime | None


class AttemptListResponse(BaseModel):
    items: list[AttemptRead]
    total: int
    limit: int
    offset: int


class IngestResponse(BaseModel):
    outcome: Literal["created", "duplicate"]
    document: DocumentRead
    version: VersionRead
    attempt: AttemptRead


class ReprocessResponse(BaseModel):
    outcome: Literal["succeeded", "failed"]
    version: VersionRead
    run: ExtractionRunRead
