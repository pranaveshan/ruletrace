"""Request and response schemas for rule-version comparison."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Direction = Literal["tightened", "relaxed", "neutral", "unknown"]
Severity = Literal["info", "low", "medium", "high", "critical"]


class ComparisonRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_version_id: uuid.UUID
    to_version_id: uuid.UUID


class RuleChangeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    change_set_id: uuid.UUID
    change_key: str
    change_type: str
    dimension: str
    concept_key: str
    category: str
    before_rule_id: uuid.UUID | None
    after_rule_id: uuid.UUID | None
    before_snapshot: dict[str, Any] | None
    after_snapshot: dict[str, Any] | None
    old_value: Any | None
    new_value: Any | None
    old_evidence: list[Any]
    new_evidence: list[Any]
    before_quote: str | None
    after_quote: str | None
    before_page_no: int | None
    after_page_no: int | None
    effective_date: date | None
    effective_date_status: str
    confidence: float
    verification_status: str
    direction: Direction
    direction_basis: str | None
    severity: Severity
    substantive: bool
    ambiguity_flags: list[str]
    review_note: str | None
    reviewed_at: datetime | None
    created_at: datetime


class RuleChangeSetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    from_version_id: uuid.UUID
    to_version_id: uuid.UUID
    scheme_key: str | None
    diff_pipeline_version: str
    config_hash: str
    status: str
    alignment_method: str
    counts: dict[str, Any]
    has_substantive_change: bool
    requires_review: bool
    blocked_reason: str | None
    created_at: datetime
    changes: list[RuleChangeRead] = Field(default_factory=list)


class RuleChangeSetSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    from_version_id: uuid.UUID
    to_version_id: uuid.UUID
    scheme_key: str | None
    status: str
    alignment_method: str
    counts: dict[str, Any]
    has_substantive_change: bool
    requires_review: bool
    blocked_reason: str | None
    created_at: datetime


class RuleChangeSetListResponse(BaseModel):
    items: list[RuleChangeSetSummary]
    total: int
    limit: int
    offset: int


class ChangeReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["confirm", "correct", "reject"]
    reason: str = Field(min_length=10, max_length=2000)
    direction: Direction | None = None
    severity: Severity | None = None
