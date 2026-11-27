"""Request and response schemas for applicant impact assessment."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Outcome = Literal[
    "potentially_affected",
    "no_identified_impact",
    "insufficient_information",
    "requires_human_review",
]
OutcomeClass = Literal[
    "potentially_affected_adverse",
    "potentially_affected_favourable",
    "possibly_affected",
    "likely_unaffected",
    "undetermined",
]
Evaluation = Literal["true", "false", "unknown", "not_evaluated"]


class ProfileCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    facts: dict[str, Any]
    as_of: date | None = None
    consent_version: str = Field(min_length=1, max_length=40)
    declared: bool = False
    consent: bool = False


class ProfileCorrection(BaseModel):
    """Correction keeps the profile id; the audit trail records the change."""

    model_config = ConfigDict(extra="forbid")

    facts: dict[str, Any] | None = None
    as_of: date | None = None
    note: str | None = Field(default=None, max_length=500)


class ProfileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    facts: dict[str, Any]
    facts_schema_version: str
    as_of: date | None
    consent_version: str
    consented_at: datetime
    deleted_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ProfileListResponse(BaseModel):
    items: list[ProfileRead]
    total: int
    limit: int
    offset: int


class SavedScholarshipCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=200)
    scheme_id: uuid.UUID | None = None
    change_set_id: uuid.UUID | None = None


class SavedScholarshipRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    profile_id: uuid.UUID
    scheme_id: uuid.UUID | None
    change_set_id: uuid.UUID | None
    label: str
    deleted_at: datetime | None
    created_at: datetime


class AssessmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile_id: uuid.UUID
    change_set_id: uuid.UUID
    saved_scholarship_id: uuid.UUID | None = None


class ImpactFactorRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    rule_change_id: uuid.UUID | None
    fact_key: str | None
    evaluation_before: Evaluation
    evaluation_after: Evaluation
    contribution: str
    detail: str


class ImpactAssessmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    change_set_id: uuid.UUID
    profile_id: uuid.UUID | None
    saved_scholarship_id: uuid.UUID | None
    outcome_class: OutcomeClass
    outcome: Outcome
    requires_review: bool
    outcome_label: str
    outcome_reason: str
    methodology_version: str
    profile_snapshot_hash: str
    input_hash: str
    facts_used: list[str]
    affected_rule_change_ids: list[str]
    affected_changes: list[dict[str, Any]]
    unknowns: list[dict[str, Any]]
    unchanged_context: list[dict[str, Any]]
    next_steps: list[str]
    scope_note: str
    official_source_url: str | None
    disclaimer: dict[str, Any]
    explanation: str
    explanation_provider: str
    rules_evaluated: int
    rules_unknown: int
    created_at: datetime
    factors: list[ImpactFactorRead] = Field(default_factory=list)


class ImpactAssessmentListResponse(BaseModel):
    items: list[ImpactAssessmentRead]
    total: int
    limit: int
    offset: int


class MethodologyRead(BaseModel):
    methodology_version: str
    outcomes: list[str]
    outcome_classes: list[str]
    logic: str
    prohibited_outputs: list[str]
    explanation: str
