"""Applicant profiles and differential impact assessments.

Applicant data is deliberately minimal: typed, self-declared facts keyed to the
controlled rule vocabulary, with explicit consent and a soft-delete path. No name,
date of birth, identity document, contact detail or free text is stored. An
assessment stores a hash of the facts used and only the fact *keys* it consulted;
the rule values and evidence it explains are public document content.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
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

IMPACT_OUTCOMES = (
    "potentially_affected",
    "no_identified_impact",
    "insufficient_information",
    "requires_human_review",
)
IMPACT_OUTCOME_CLASSES = (
    "potentially_affected_adverse",
    "potentially_affected_favourable",
    "possibly_affected",
    "likely_unaffected",
    "undetermined",
)
IMPACT_EVALUATIONS = ("true", "false", "unknown", "not_evaluated")
IMPACT_CONTRIBUTIONS = ("primary", "contributing", "contextual", "unknown_source")

_JSON_TYPE = JSONB(astext_type=Text()).with_variant(JSON(), "sqlite")


class ApplicantProfile(TimestampMixin, Base):
    __tablename__ = "applicant_profile"
    __table_args__ = (
        CheckConstraint(
            "deleted_at IS NULL OR deleted_at >= created_at", name="deleted_after_created"
        ),
        Index("ix_applicant_profile_owner", "owner_ref", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_ref: Mapped[str | None] = mapped_column(String(120))
    facts: Mapped[dict[str, Any]] = mapped_column(_JSON_TYPE, nullable=False, default=dict)
    facts_schema_version: Mapped[str] = mapped_column(
        String(40), nullable=False, default="impact-facts-v1"
    )
    facts_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    as_of: Mapped[date | None] = mapped_column(Date)
    consent_version: Mapped[str] = mapped_column(String(40), nullable=False)
    consented_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SavedScholarship(TimestampMixin, Base):
    __tablename__ = "saved_scholarship"
    __table_args__ = (
        UniqueConstraint(
            "profile_id", "scheme_id", "change_set_id", name="uq_saved_scholarship_target"
        ),
        CheckConstraint(
            "scheme_id IS NOT NULL OR change_set_id IS NOT NULL", name="target_required"
        ),
        Index("ix_saved_scholarship_profile", "profile_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    profile_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("applicant_profile.id", ondelete="CASCADE"),
        nullable=False,
    )
    scheme_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("scheme.id", ondelete="SET NULL")
    )
    change_set_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("rule_change_set.id", ondelete="SET NULL")
    )
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ImpactAssessment(Base):
    __tablename__ = "impact_assessment"
    __table_args__ = (
        CheckConstraint(f"outcome_class IN {IMPACT_OUTCOME_CLASSES}", name="outcome_class_allowed"),
        CheckConstraint(f"outcome IN {IMPACT_OUTCOMES}", name="outcome_allowed"),
        CheckConstraint("rules_evaluated >= 0", name="rules_evaluated_non_negative"),
        CheckConstraint("rules_unknown >= 0", name="rules_unknown_non_negative"),
        Index("ix_impact_assessment_change", "change_set_id", "outcome_class"),
        Index("ix_impact_assessment_profile", "profile_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    change_set_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("rule_change_set.id", ondelete="CASCADE"),
        nullable=False,
    )
    profile_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("applicant_profile.id", ondelete="CASCADE")
    )
    saved_scholarship_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("saved_scholarship.id", ondelete="SET NULL")
    )
    outcome_class: Mapped[str] = mapped_column(String(40), nullable=False)
    outcome: Mapped[str] = mapped_column(String(40), nullable=False)
    requires_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    outcome_label: Mapped[str] = mapped_column(Text, nullable=False)
    outcome_reason: Mapped[str] = mapped_column(Text, nullable=False)
    methodology_version: Mapped[str] = mapped_column(String(40), nullable=False)
    profile_snapshot_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    input_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    facts_used: Mapped[list[str]] = mapped_column(_JSON_TYPE, nullable=False, default=list)
    affected_rule_change_ids: Mapped[list[str]] = mapped_column(
        _JSON_TYPE, nullable=False, default=list
    )
    unknowns: Mapped[list[Any]] = mapped_column(_JSON_TYPE, nullable=False, default=list)
    unchanged_context: Mapped[list[Any]] = mapped_column(_JSON_TYPE, nullable=False, default=list)
    affected_changes: Mapped[list[Any]] = mapped_column(_JSON_TYPE, nullable=False, default=list)
    next_steps: Mapped[list[str]] = mapped_column(_JSON_TYPE, nullable=False, default=list)
    scope_note: Mapped[str] = mapped_column(Text, nullable=False)
    official_source_url: Mapped[str | None] = mapped_column(Text)
    disclaimer: Mapped[dict[str, Any]] = mapped_column(_JSON_TYPE, nullable=False, default=dict)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    explanation_provider: Mapped[str] = mapped_column(String(80), nullable=False)
    rules_evaluated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rules_unknown: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ImpactFactor(Base):
    __tablename__ = "impact_factor"
    __table_args__ = (
        CheckConstraint(f"evaluation_before IN {IMPACT_EVALUATIONS}", name="before_allowed"),
        CheckConstraint(f"evaluation_after IN {IMPACT_EVALUATIONS}", name="after_allowed"),
        CheckConstraint(f"contribution IN {IMPACT_CONTRIBUTIONS}", name="contribution_allowed"),
        Index("ix_impact_factor_assessment", "assessment_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    assessment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("impact_assessment.id", ondelete="CASCADE"),
        nullable=False,
    )
    rule_change_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("rule_change.id", ondelete="SET NULL")
    )
    fact_key: Mapped[str | None] = mapped_column(String(120))
    evaluation_before: Mapped[str] = mapped_column(String(20), nullable=False)
    evaluation_after: Mapped[str] = mapped_column(String(20), nullable=False)
    contribution: Mapped[str] = mapped_column(String(20), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
