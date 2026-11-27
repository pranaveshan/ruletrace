"""Version comparison: change sets and typed rule changes.

A change set never mutates either version's rules. It stores immutable snapshots
and evidence references for both sides so a review decision remains auditable even
if a rule is later corrected.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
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

from app.models.base import Base

CHANGE_TYPES = (
    "requirement_added",
    "requirement_removed",
    "threshold_changed",
    "deadline_changed",
    "document_requirement_added",
    "document_requirement_removed",
    "document_requirement_changed",
    "course_changed",
    "education_condition_changed",
    "benefit_amount_changed",
    "effective_date_changed",
    "operator_changed",
    "enum_set_changed",
    "category_changed",
    "institution_changed",
    "subject_changed",
    "modality_changed",
    "scope_changed",
    "logic_changed",
    "exception_added",
    "exception_removed",
    "editorial_change",
    "alignment_unconfirmed",
    "unparsed_change",
)
CHANGE_STATUSES = ("draft", "blocked", "reviewed")
CHANGE_VERIFICATION = ("pending", "needs_review", "verified", "rejected")
CHANGE_DIRECTIONS = ("tightened", "relaxed", "neutral", "unknown")
CHANGE_SEVERITIES = ("info", "low", "medium", "high", "critical")
ALIGNMENT_METHODS = ("structured_key", "similarity", "mixed")

_JSON_TYPE = JSONB(astext_type=Text()).with_variant(JSON(), "sqlite")


class RuleChangeSet(Base):
    __tablename__ = "rule_change_set"
    __table_args__ = (
        UniqueConstraint(
            "from_version_id", "to_version_id", "config_hash", name="uq_change_set_pair_config"
        ),
        CheckConstraint(f"status IN {CHANGE_STATUSES}", name="status_allowed"),
        CheckConstraint(
            f"alignment_method IN {ALIGNMENT_METHODS}", name="alignment_method_allowed"
        ),
        Index("ix_change_set_document", "document_id", "created_at"),
        Index("ix_change_set_status", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document.id", ondelete="CASCADE"), nullable=False
    )
    from_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document_version.id", ondelete="CASCADE"), nullable=False
    )
    to_version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document_version.id", ondelete="CASCADE"), nullable=False
    )
    scheme_key: Mapped[str | None] = mapped_column(String(80))
    diff_pipeline_version: Mapped[str] = mapped_column(String(40), nullable=False)
    config_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    alignment_method: Mapped[str] = mapped_column(String(20), nullable=False)
    counts: Mapped[dict[str, Any]] = mapped_column(_JSON_TYPE, nullable=False, default=dict)
    has_substantive_change: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    requires_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    blocked_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class RuleChange(Base):
    __tablename__ = "rule_change"
    __table_args__ = (
        UniqueConstraint("change_set_id", "change_key", name="uq_rule_change_key"),
        CheckConstraint(f"change_type IN {CHANGE_TYPES}", name="change_type_allowed"),
        CheckConstraint(
            f"verification_status IN {CHANGE_VERIFICATION}", name="verification_status_allowed"
        ),
        CheckConstraint(f"direction IN {CHANGE_DIRECTIONS}", name="direction_allowed"),
        CheckConstraint(f"severity IN {CHANGE_SEVERITIES}", name="severity_allowed"),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence_range"),
        Index("ix_rule_change_set", "change_set_id"),
        Index("ix_rule_change_status", "verification_status", "direction"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    change_set_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("rule_change_set.id", ondelete="CASCADE"), nullable=False
    )
    change_key: Mapped[str] = mapped_column(String(200), nullable=False)
    change_type: Mapped[str] = mapped_column(String(40), nullable=False)
    dimension: Mapped[str] = mapped_column(String(40), nullable=False)
    concept_key: Mapped[str] = mapped_column(String(80), nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    before_rule_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("rule.id", ondelete="SET NULL")
    )
    after_rule_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("rule.id", ondelete="SET NULL")
    )
    before_snapshot: Mapped[dict[str, Any] | None] = mapped_column(_JSON_TYPE)
    after_snapshot: Mapped[dict[str, Any] | None] = mapped_column(_JSON_TYPE)
    old_value: Mapped[Any | None] = mapped_column(_JSON_TYPE)
    new_value: Mapped[Any | None] = mapped_column(_JSON_TYPE)
    old_evidence: Mapped[list[Any]] = mapped_column(_JSON_TYPE, nullable=False, default=list)
    new_evidence: Mapped[list[Any]] = mapped_column(_JSON_TYPE, nullable=False, default=list)
    before_quote: Mapped[str | None] = mapped_column(Text)
    after_quote: Mapped[str | None] = mapped_column(Text)
    before_page_no: Mapped[int | None] = mapped_column(Integer)
    after_page_no: Mapped[int | None] = mapped_column(Integer)
    effective_date: Mapped[date | None] = mapped_column(Date)
    effective_date_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="unknown"
    )
    confidence: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    direction: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    direction_basis: Mapped[str | None] = mapped_column(String(120))
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="medium")
    substantive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    ambiguity_flags: Mapped[list[str]] = mapped_column(_JSON_TYPE, nullable=False, default=list)
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by_ref: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
