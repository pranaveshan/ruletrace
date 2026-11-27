"""Request and response schemas for the source registry."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.sources.validation import normalize_domain

SLUG_PATTERN = r"^[a-z0-9][a-z0-9-]{2,119}$"
SHA256_PATTERN = r"^[0-9a-f]{64}$"

JurisdictionLevel = Literal["central", "state", "ut", "institution"]
TrustTier = Literal["T1", "T2", "T3"]
MonitoringStatus = Literal["enabled", "disabled", "review_required"]
SourceType = Literal[
    "notification_portal",
    "scholarship_portal",
    "department_website",
    "gazette",
    "institution_website",
    "other",
]
DiscoveryMode = Literal["listing_page", "sitemap", "manual_url", "feed"]
SchemeLevel = Literal["central", "state", "ut", "institution"]
SchemeStatus = Literal["active", "discontinued", "unknown"]
SchemeReviewStatus = Literal["pending_review", "approved", "overturned"]

Slug = Annotated[str, Field(pattern=SLUG_PATTERN)]


class SchemeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scheme_key: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_-]{2,79}$")]
    name: Annotated[str, Field(min_length=3, max_length=300)]
    administering_body: Annotated[str, Field(min_length=3, max_length=300)]
    level: SchemeLevel
    state_code: Annotated[str | None, Field(max_length=8)] = None
    status: SchemeStatus = "unknown"
    is_fictional: bool = False


class SchemeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    scheme_key: str
    name: str
    administering_body: str
    level: str
    state_code: str | None
    status: str
    is_fictional: bool
    review_status: str
    previous_review_status: str | None
    review_note: str | None
    reviewed_by_ref: str | None
    reviewed_at: datetime | None


class SchemeListResponse(BaseModel):
    items: list[SchemeRead]
    total: int
    limit: int
    offset: int


class SourceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: Slug
    name: Annotated[str, Field(min_length=3, max_length=300)]
    issuing_authority: Annotated[str, Field(min_length=3, max_length=300)]
    jurisdiction_level: JurisdictionLevel
    state_code: Annotated[str | None, Field(max_length=8)] = None
    trust_tier: TrustTier
    source_type: SourceType
    base_url: Annotated[str, Field(min_length=10, max_length=2000)]
    allowed_domains: Annotated[list[str], Field(min_length=1, max_length=20)]
    discovery_mode: DiscoveryMode = "listing_page"
    listing_urls: dict[str, Any] = Field(default_factory=dict)
    monitoring_interval_minutes: Annotated[int, Field(ge=30, le=10080)] = 720
    max_concurrency: Annotated[int, Field(ge=1, le=5)] = 1
    allowed_content_types: list[str] = Field(
        default_factory=lambda: ["application/pdf", "text/html"]
    )
    robots_policy_reviewed_at: date | None = None
    terms_review_notes: Annotated[str | None, Field(max_length=2000)] = None
    initial_scheme_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    is_fictional: bool = False

    @field_validator("allowed_domains")
    @classmethod
    def _normalize_domains(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(normalize_domain(item) for item in value))


class SourceUpdate(BaseModel):
    """Partial update. Status and approval fields are never client-settable."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str | None, Field(min_length=3, max_length=300)] = None
    issuing_authority: Annotated[str | None, Field(min_length=3, max_length=300)] = None
    jurisdiction_level: JurisdictionLevel | None = None
    state_code: Annotated[str | None, Field(max_length=8)] = None
    trust_tier: TrustTier | None = None
    source_type: SourceType | None = None
    base_url: Annotated[str | None, Field(min_length=10, max_length=2000)] = None
    allowed_domains: Annotated[list[str], Field(min_length=1, max_length=20)] | None = None
    discovery_mode: DiscoveryMode | None = None
    listing_urls: dict[str, Any] | None = None
    monitoring_interval_minutes: Annotated[int | None, Field(ge=30, le=10080)] = None
    max_concurrency: Annotated[int | None, Field(ge=1, le=5)] = None
    allowed_content_types: list[str] | None = None
    robots_policy_reviewed_at: date | None = None
    terms_review_notes: Annotated[str | None, Field(max_length=2000)] = None

    @field_validator("allowed_domains")
    @classmethod
    def _normalize_domains(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return list(dict.fromkeys(normalize_domain(item) for item in value))


class SourceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    name: str
    issuing_authority: str
    jurisdiction_level: str
    state_code: str | None
    trust_tier: str
    source_type: str
    base_url: str
    allowed_domains: list[str]
    discovery_mode: str
    listing_urls: dict[str, Any]
    monitoring_interval_minutes: int
    max_concurrency: int
    allowed_content_types: list[str]
    monitoring_status: str
    robots_policy_reviewed_at: date | None
    terms_review_notes: str | None
    approved_by_ref: str | None
    approved_at: datetime | None
    last_successful_check_at: datetime | None
    last_observed_document_sha256: str | None
    is_fictional: bool
    schemes: list[SchemeRead]
    created_at: datetime
    updated_at: datetime


class SourceListResponse(BaseModel):
    items: list[SourceRead]
    total: int
    limit: int
    offset: int


class StatusChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: MonitoringStatus
    reason: Annotated[str, Field(min_length=10, max_length=2000)]


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, Field(min_length=10, max_length=2000)]
    robots_policy_reviewed_at: date | None = None
    terms_review_notes: Annotated[str | None, Field(max_length=2000)] = None


class CheckOutcomeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: Literal["success", "failure"]
    checked_at: datetime | None = None
    document_sha256: Annotated[str | None, Field(pattern=SHA256_PATTERN)] = None


class LinkSchemeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scheme_id: uuid.UUID


class AuditEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    occurred_at: datetime
    actor_type: str
    actor_ref: str
    action: str
    target_type: str
    target_id: uuid.UUID | None
    source_id: uuid.UUID | None
    changes: dict[str, Any]
    reason: str | None
    request_id: str | None
    prev_hash: str | None
    event_hash: str


class AuditVerifyResponse(BaseModel):
    valid: bool
    checked: int
    first_invalid_id: int | None = None
