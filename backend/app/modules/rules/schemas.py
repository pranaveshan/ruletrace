"""Strict Pydantic schema for the rule AST and rule-extraction API."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.rules.vocabulary import Modality, ValueType

Operator = Literal[
    "eq", "neq", "lt", "lte", "gt", "gte", "in", "not_in", "between", "exists", "matches_text"
]
SourceKind = Literal["text", "table", "ocr", "manual"]


class RuleValue(BaseModel):
    """A value as written plus its typed interpretation.

    ``parsed`` is never fabricated: validation requires ``raw`` to be an exact
    substring of the evidence quote and rejects a missing interpretation unless the
    rule is explicitly flagged ``value_unparsed``.
    """

    model_config = ConfigDict(extra="forbid")

    type: ValueType
    parsed: Any = None
    raw: str = Field(min_length=1, max_length=500)
    unit: str | None = Field(default=None, max_length=40)


class RuleRange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lower: RuleValue
    upper: RuleValue


class ComparisonNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fact: str = Field(min_length=3, max_length=120)
    op: Operator
    value: RuleValue | None = None
    range: RuleRange | None = None
    modality: Modality
    source_kind: SourceKind | None = None

    @model_validator(mode="after")
    def _value_shape(self) -> ComparisonNode:
        if self.op == "exists":
            if self.value is not None or self.range is not None:
                raise ValueError("exists takes no value or range")
            return self
        if self.op == "between":
            if self.range is None or self.value is not None:
                raise ValueError("between requires exactly one range")
            return self
        if self.value is None or self.range is not None:
            raise ValueError(f"{self.op} requires exactly one value")
        return self


class GroupNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operator: Literal["ALL", "ANY", "NONE"]
    children: list[Node] = Field(min_length=2)


Node = ComparisonNode | GroupNode
GroupNode.model_rebuild()


class RuleTemporal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    effective_from: date | None = None
    effective_to: date | None = None
    applies_to_cycle: str | None = Field(default=None, max_length=80)
    note: str | None = Field(default=None, max_length=500)


class RuleScope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state_codes: list[str] = Field(default_factory=list, max_length=40)
    category_codes: list[str] = Field(default_factory=list, max_length=40)
    level: str | None = Field(default=None, max_length=40)
    cycle: str | None = Field(default=None, max_length=40)

    @model_validator(mode="after")
    def _bounded_codes(self) -> RuleScope:
        for code in [*self.state_codes, *self.category_codes]:
            if not code or len(code) > 40:
                raise ValueError("scope codes must be 1..40 characters")
        return self


# --- request / response ---------------------------------------------------


class RuleExtractionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Reserved for a future assist model. The deterministic extractor ignores it
    # and the run records the configured model/prompt versions regardless.
    note: str | None = Field(default=None, max_length=500)


class EvidenceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    page_no: int
    char_start: int
    char_end: int
    quote: str
    quote_sha256: str
    evidence_quality: str
    validation_state: str
    validated_at: datetime | None


class RuleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    version_id: uuid.UUID
    document_id: uuid.UUID
    extraction_run_id: uuid.UUID
    candidate_fingerprint: str
    scheme_key: str | None
    category: str
    concept_key: str
    rule_schema_version: str
    subject: str
    logic: dict[str, Any]
    scope: dict[str, Any]
    modality: str
    temporal: dict[str, Any]
    exceptions: list[Any]
    ambiguity_flags: list[str]
    evidence_quality: str
    extraction_confidence: float
    extraction_method: str
    verification_status: str
    supersedes_rule_id: uuid.UUID | None
    revision_no: int
    rule_fingerprint: str
    verified_at: datetime | None
    verified_by_ref: str | None
    review_note: str | None
    is_fictional: bool
    created_at: datetime
    updated_at: datetime
    evidence: list[EvidenceRead] = Field(default_factory=list)


class RuleDetail(RuleRead):
    pass


class RuleListResponse(BaseModel):
    items: list[RuleRead]
    total: int
    limit: int
    offset: int


class CandidateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    run_id: uuid.UUID
    version_id: uuid.UUID
    candidate_fingerprint: str
    category: str
    concept_key: str
    proposed_payload: dict[str, Any]
    page_no: int
    char_start: int
    char_end: int
    quote: str
    quote_sha256: str
    method: str
    confidence: float
    validation_status: str
    validation_detail: str | None
    promoted_rule_id: uuid.UUID | None
    created_at: datetime


class CandidateListResponse(BaseModel):
    items: list[CandidateRead]
    total: int
    limit: int
    offset: int


class RuleRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    version_id: uuid.UUID
    page_run_id: uuid.UUID
    pipeline_version: str
    model_name: str
    model_version: str
    prompt_version: str
    config_hash: str
    status: str
    stats: dict[str, Any]
    started_at: datetime
    finished_at: datetime | None
    created_at: datetime
    raw_output: dict[str, Any] | None = None


class RuleRunListResponse(BaseModel):
    items: list[RuleRunRead]
    total: int
    limit: int
    offset: int


class RuleExtractionResponse(BaseModel):
    run: RuleRunRead
    candidates: list[CandidateRead]
    rules: list[RuleRead]
    created: bool


class RuleCorrectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field(min_length=10, max_length=2000)
    logic: dict[str, Any] | None = None
    scope: RuleScope | None = None
    modality: Modality | None = None
    temporal: RuleTemporal | None = None
    ambiguity_flags: list[str] | None = Field(default=None, max_length=20)


class RuleVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["verified", "rejected"]
    reason: str = Field(min_length=10, max_length=2000)
