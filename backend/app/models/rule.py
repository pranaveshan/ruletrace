"""Structured rule extraction: runs, quarantined candidates, rules and evidence.

The pipeline never writes a rule without a verbatim evidence span. A run stores the
original extractor output (``raw_output``) for audit even when candidates fail
validation. Rules are append-only: reviewer corrections create a new revision and
mark the old row ``superseded``; nothing rewrites historical logic in place.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import JSON

from app.models.base import Base, TimestampMixin

RULE_CATEGORIES = (
    "income_threshold",
    "education_requirement",
    "minimum_marks",
    "eligible_courses",
    "eligible_institutions",
    "age_requirement",
    "category_condition",
    "required_documents",
    "application_opening_date",
    "application_deadline",
    "renewal_condition",
    "benefit_amount",
)
RULE_RUN_STATUSES = ("running", "succeeded", "partial", "failed")
CANDIDATE_VALIDATION_STATUSES = (
    "pending",
    "valid",
    "invalid_quote",
    "invalid_schema",
    "duplicate",
    "rejected",
)
RULE_VERIFICATION_STATUSES = (
    "needs_review",
    "candidate",
    "under_review",
    "verified",
    "rejected",
    "superseded",
)
RULE_MODALITIES = ("mandatory", "conditional", "discretionary", "informational")
RULE_EXTRACTION_METHODS = ("deterministic", "assist", "reviewer_authored")
EVIDENCE_QUALITIES = ("text", "table", "ocr", "manual")
EVIDENCE_VALIDATION_STATES = ("valid", "stale", "failed")

_JSON_TYPE = JSONB(astext_type=Text()).with_variant(JSON(), "sqlite")


class RuleExtractionRun(Base):
    __tablename__ = "rule_extraction_run"
    __table_args__ = (
        UniqueConstraint("version_id", "config_hash", name="uq_rule_run_config"),
        CheckConstraint(f"status IN {RULE_RUN_STATUSES}", name="status_allowed"),
        Index("ix_rule_run_version", "version_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("document_version.id", ondelete="CASCADE"),
        nullable=False,
    )
    page_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("extraction_run.id", ondelete="CASCADE"), nullable=False
    )
    pipeline_version: Mapped[str] = mapped_column(String(40), nullable=False)
    model_name: Mapped[str] = mapped_column(String(80), nullable=False)
    model_version: Mapped[str] = mapped_column(String(40), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(60), nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="running")
    stats: Mapped[dict[str, Any]] = mapped_column(_JSON_TYPE, nullable=False, default=dict)
    raw_output: Mapped[dict[str, Any]] = mapped_column(_JSON_TYPE, nullable=False, default=dict)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class RuleCandidate(Base):
    __tablename__ = "rule_candidate"
    __table_args__ = (
        UniqueConstraint("run_id", "candidate_fingerprint", name="uq_rule_candidate_fingerprint"),
        CheckConstraint(f"category IN {RULE_CATEGORIES}", name="category_allowed"),
        CheckConstraint(
            f"validation_status IN {CANDIDATE_VALIDATION_STATUSES}",
            name="validation_status_allowed",
        ),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence_range"),
        Index("ix_rule_candidate_version", "version_id", "validation_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rule_extraction_run.id", ondelete="CASCADE"),
        nullable=False,
    )
    version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("document_version.id", ondelete="CASCADE"),
        nullable=False,
    )
    candidate_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    concept_key: Mapped[str] = mapped_column(String(80), nullable=False)
    proposed_payload: Mapped[dict[str, Any]] = mapped_column(
        _JSON_TYPE, nullable=False, default=dict
    )
    page_no: Mapped[int] = mapped_column(Integer, nullable=False)
    char_start: Mapped[int] = mapped_column(Integer, nullable=False)
    char_end: Mapped[int] = mapped_column(Integer, nullable=False)
    quote: Mapped[str] = mapped_column(Text, nullable=False)
    quote_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    method: Mapped[str] = mapped_column(String(20), nullable=False, default="deterministic")
    confidence: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    validation_status: Mapped[str] = mapped_column(String(20), nullable=False)
    validation_detail: Mapped[str | None] = mapped_column(Text)
    promoted_rule_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("rule.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Rule(TimestampMixin, Base):
    __tablename__ = "rule"
    __table_args__ = (
        UniqueConstraint("version_id", "rule_fingerprint", name="uq_rule_fingerprint"),
        CheckConstraint(f"category IN {RULE_CATEGORIES}", name="category_allowed"),
        CheckConstraint(f"modality IN {RULE_MODALITIES}", name="modality_allowed"),
        CheckConstraint(
            f"verification_status IN {RULE_VERIFICATION_STATUSES}",
            name="verification_status_allowed",
        ),
        CheckConstraint(
            f"extraction_method IN {RULE_EXTRACTION_METHODS}", name="extraction_method_allowed"
        ),
        CheckConstraint(
            f"evidence_quality IN {EVIDENCE_QUALITIES}", name="evidence_quality_allowed"
        ),
        CheckConstraint(
            "extraction_confidence >= 0 AND extraction_confidence <= 1",
            name="confidence_range",
        ),
        CheckConstraint("revision_no >= 1", name="revision_positive"),
        Index("ix_rule_version", "version_id", "category"),
        Index("ix_rule_status", "verification_status"),
        Index("ix_rule_document", "document_id", "concept_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("document_version.id", ondelete="CASCADE"),
        nullable=False,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document.id", ondelete="CASCADE"), nullable=False
    )
    extraction_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rule_extraction_run.id", ondelete="CASCADE"),
        nullable=False,
    )
    candidate_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    scheme_key: Mapped[str | None] = mapped_column(String(80))
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    concept_key: Mapped[str] = mapped_column(String(80), nullable=False)
    rule_schema_version: Mapped[str] = mapped_column(String(40), nullable=False)
    subject: Mapped[str] = mapped_column(String(120), nullable=False)
    logic: Mapped[dict[str, Any]] = mapped_column(_JSON_TYPE, nullable=False)
    scope: Mapped[dict[str, Any]] = mapped_column(_JSON_TYPE, nullable=False, default=dict)
    modality: Mapped[str] = mapped_column(String(20), nullable=False)
    temporal: Mapped[dict[str, Any]] = mapped_column(_JSON_TYPE, nullable=False, default=dict)
    exceptions: Mapped[list[Any]] = mapped_column(_JSON_TYPE, nullable=False, default=list)
    ambiguity_flags: Mapped[list[str]] = mapped_column(_JSON_TYPE, nullable=False, default=list)
    evidence_quality: Mapped[str] = mapped_column(String(20), nullable=False, default="text")
    extraction_confidence: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    extraction_method: Mapped[str] = mapped_column(String(20), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(20), nullable=False)
    supersedes_rule_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("rule.id", ondelete="SET NULL")
    )
    revision_no: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    rule_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_by_ref: Mapped[str | None] = mapped_column(String(120))
    review_note: Mapped[str | None] = mapped_column(Text)
    is_fictional: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class RuleEvidence(Base):
    __tablename__ = "rule_evidence"
    __table_args__ = (
        CheckConstraint(
            f"validation_state IN {EVIDENCE_VALIDATION_STATES}", name="validation_state_allowed"
        ),
        CheckConstraint(f"evidence_quality IN {EVIDENCE_QUALITIES}", name="quality_allowed"),
        Index("ix_rule_evidence_rule", "rule_id"),
        Index("ix_rule_evidence_version_page", "version_id", "page_no"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    rule_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("rule.id", ondelete="CASCADE"), nullable=False
    )
    page_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("extraction_run.id", ondelete="CASCADE"), nullable=False
    )
    version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("document_version.id", ondelete="CASCADE"),
        nullable=False,
    )
    page_no: Mapped[int] = mapped_column(Integer, nullable=False)
    char_start: Mapped[int] = mapped_column(Integer, nullable=False)
    char_end: Mapped[int] = mapped_column(Integer, nullable=False)
    quote: Mapped[str] = mapped_column(Text, nullable=False)
    quote_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    evidence_quality: Mapped[str] = mapped_column(String(20), nullable=False, default="text")
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    validation_state: Mapped[str] = mapped_column(String(20), nullable=False, default="valid")
