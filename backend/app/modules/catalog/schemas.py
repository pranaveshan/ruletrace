"""Schemas for the approved-source and verified-rule catalog."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

TrustTier = Literal["T1", "T2", "T3"]
Direction = Literal["tightened", "relaxed", "neutral", "unknown"]


class SourceSchemeRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    scheme_key: str
    name: str


class SourceSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    name: str
    issuing_authority: str
    jurisdiction_level: str
    trust_tier: str
    source_type: str
    base_url: str
    monitoring_status: str
    approved_at: datetime | None
    is_fictional: bool


class SourceDetail(SourceSummary):
    schemes: list[SourceSchemeRef] = Field(default_factory=list)


class SourceListResponse(BaseModel):
    items: list[SourceSummary]
    total: int
    limit: int
    offset: int


class VersionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    version_no: int
    status: str
    content_sha256: str
    retrieved_at: datetime
    published_at: date | None
    page_count: int
    ocr_page_count: int
    is_current: bool


class DocumentSummary(BaseModel):
    id: uuid.UUID
    title: str
    doc_type: str
    scheme_key: str | None
    canonical_url: str
    is_fictional: bool
    version_count: int
    source_id: uuid.UUID | None = None
    source_name: str = ""
    source_url: str = ""
    current_version: VersionSummary | None = None


class DocumentDetail(DocumentSummary):
    versions: list[VersionSummary] = Field(default_factory=list)


class DocumentListResponse(BaseModel):
    items: list[DocumentSummary]
    total: int
    limit: int
    offset: int


class VersionRead(VersionSummary):
    document_id: uuid.UUID
    final_url: str
    content_type: str
    content_length: int
    pipeline_version: str


class EvidenceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    rule_id: uuid.UUID
    version_id: uuid.UUID
    page_no: int
    char_start: int
    char_end: int
    quote: str
    quote_sha256: str
    evidence_quality: str
    validation_state: str


class RuleSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    version_id: uuid.UUID
    document_id: uuid.UUID
    scheme_key: str | None
    category: str
    concept_key: str
    subject: str
    modality: str
    temporal: dict[str, Any]
    verification_status: str
    extraction_confidence: float
    created_at: datetime
    document_title: str = ""
    document_url: str = ""
    source_name: str = ""
    source_base_url: str = ""
    version_no: int = 0


class RuleDetail(RuleSummary):
    logic: dict[str, Any]
    scope: dict[str, Any]
    exceptions: list[Any]
    ambiguity_flags: list[str]
    evidence: list[EvidenceRead] = Field(default_factory=list)


class RuleListResponse(BaseModel):
    items: list[RuleSummary]
    total: int
    limit: int
    offset: int


class RuleChangeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    change_set_id: uuid.UUID
    change_type: str
    dimension: str
    concept_key: str
    category: str
    direction: Direction
    document_id: uuid.UUID | None = None
    document_title: str = ""
    document_url: str = ""
    source_name: str = ""
    source_base_url: str = ""
    from_version_no: int = 0
    to_version_no: int = 0
    old_value: Any | None
    new_value: Any | None
    before_quote: str | None
    after_quote: str | None
    before_page_no: int | None
    after_page_no: int | None
    effective_date: date | None
    confidence: float
    verification_status: str
    substantive: bool
    severity: str
    created_at: datetime


class RuleChangeListResponse(BaseModel):
    items: list[RuleChangeRead]
    total: int
    limit: int
    offset: int
