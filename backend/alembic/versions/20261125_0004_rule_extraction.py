"""Structured rule extraction: runs, candidates, rules and evidence.

Revision ID: 0004_rule_extraction
Revises: 0003_document_ingestion
Create Date: 2026-11-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_rule_extraction"
down_revision: str | None = "0003_document_ingestion"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CATEGORIES = (
    "'income_threshold', 'education_requirement', 'minimum_marks', 'eligible_courses', "
    "'eligible_institutions', 'age_requirement', 'category_condition', 'required_documents', "
    "'application_opening_date', 'application_deadline', 'renewal_condition', 'benefit_amount'"
)
VERIFICATION = "'needs_review', 'candidate', 'under_review', 'verified', 'rejected', 'superseded'"


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "rule_extraction_run",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("page_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pipeline_version", sa.String(length=40), nullable=False),
        sa.Column("model_name", sa.String(length=80), nullable=False),
        sa.Column("model_version", sa.String(length=40), nullable=False),
        sa.Column("prompt_version", sa.String(length=60), nullable=False),
        sa.Column("config_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column(
            "stats",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "raw_output",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
        ),
        sa.CheckConstraint(
            "status IN ('running', 'succeeded', 'partial', 'failed')", name="status_allowed"
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["document_version.id"],
            name="fk_rule_run_version_id_document_version",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["page_run_id"],
            ["extraction_run.id"],
            name="fk_rule_run_page_run_id_extraction_run",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_rule_extraction_run"),
        sa.UniqueConstraint("version_id", "config_hash", name="uq_rule_run_config"),
    )
    op.create_index(
        "ix_rule_run_version", "rule_extraction_run", ["version_id", "created_at"]
    )

    op.create_table(
        "rule",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("extraction_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("candidate_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("scheme_key", sa.String(length=80), nullable=True),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("concept_key", sa.String(length=80), nullable=False),
        sa.Column("rule_schema_version", sa.String(length=40), nullable=False),
        sa.Column("subject", sa.String(length=120), nullable=False),
        sa.Column("logic", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("scope", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("modality", sa.String(length=20), nullable=False),
        sa.Column("temporal", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("exceptions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("ambiguity_flags", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("evidence_quality", sa.String(length=20), nullable=False),
        sa.Column("extraction_confidence", sa.Numeric(4, 3), nullable=False),
        sa.Column("extraction_method", sa.String(length=20), nullable=False),
        sa.Column("verification_status", sa.String(length=20), nullable=False),
        sa.Column("supersedes_rule_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("revision_no", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("rule_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_by_ref", sa.String(length=120), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("is_fictional", sa.Boolean(), nullable=False, server_default=sa.false()),
        *_timestamps(),
        sa.CheckConstraint(f"category IN ({CATEGORIES})", name="category_allowed"),
        sa.CheckConstraint(
            "modality IN ('mandatory', 'conditional', 'discretionary', 'informational')",
            name="modality_allowed",
        ),
        sa.CheckConstraint(
            f"verification_status IN ({VERIFICATION})", name="verification_status_allowed"
        ),
        sa.CheckConstraint(
            "extraction_method IN ('deterministic', 'assist', 'reviewer_authored')",
            name="extraction_method_allowed",
        ),
        sa.CheckConstraint(
            "evidence_quality IN ('text', 'table', 'ocr', 'manual')", name="evidence_quality_allowed"
        ),
        sa.CheckConstraint(
            "extraction_confidence >= 0 AND extraction_confidence <= 1", name="confidence_range"
        ),
        sa.CheckConstraint("revision_no >= 1", name="revision_positive"),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["document_version.id"],
            name="fk_rule_version_id_document_version",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"], ["document.id"], name="fk_rule_document_id_document", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["extraction_run_id"],
            ["rule_extraction_run.id"],
            name="fk_rule_run_id_rule_extraction_run",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["supersedes_rule_id"], ["rule.id"], name="fk_rule_supersedes_rule", ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_rule"),
        sa.UniqueConstraint("version_id", "rule_fingerprint", name="uq_rule_fingerprint"),
    )
    op.create_index("ix_rule_version", "rule", ["version_id", "category"])
    op.create_index("ix_rule_status", "rule", ["verification_status"])
    op.create_index("ix_rule_document", "rule", ["document_id", "concept_key"])

    op.create_table(
        "rule_candidate",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("candidate_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("concept_key", sa.String(length=80), nullable=False),
        sa.Column("proposed_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("page_no", sa.Integer(), nullable=False),
        sa.Column("char_start", sa.Integer(), nullable=False),
        sa.Column("char_end", sa.Integer(), nullable=False),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.Column("quote_sha256", sa.String(length=64), nullable=False),
        sa.Column("method", sa.String(length=20), nullable=False),
        sa.Column("confidence", sa.Numeric(4, 3), nullable=False),
        sa.Column("validation_status", sa.String(length=20), nullable=False),
        sa.Column("validation_detail", sa.Text(), nullable=True),
        sa.Column("promoted_rule_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
        ),
        sa.CheckConstraint(f"category IN ({CATEGORIES})", name="category_allowed"),
        sa.CheckConstraint(
            "validation_status IN ('pending', 'valid', 'invalid_quote', 'invalid_schema', "
            "'duplicate', 'rejected')",
            name="validation_status_allowed",
        ),
        sa.CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence_range"),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["rule_extraction_run.id"],
            name="fk_rule_candidate_run_id_rule_extraction_run",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["document_version.id"],
            name="fk_rule_candidate_version_id_document_version",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["promoted_rule_id"], ["rule.id"], name="fk_rule_candidate_promoted_rule", ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_rule_candidate"),
        sa.UniqueConstraint(
            "run_id", "candidate_fingerprint", name="uq_rule_candidate_fingerprint"
        ),
    )
    op.create_index(
        "ix_rule_candidate_version", "rule_candidate", ["version_id", "validation_status"]
    )

    op.create_table(
        "rule_evidence",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("rule_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("page_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("page_no", sa.Integer(), nullable=False),
        sa.Column("char_start", sa.Integer(), nullable=False),
        sa.Column("char_end", sa.Integer(), nullable=False),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.Column("quote_sha256", sa.String(length=64), nullable=False),
        sa.Column("evidence_quality", sa.String(length=20), nullable=False),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("validation_state", sa.String(length=20), nullable=False),
        sa.CheckConstraint(
            "validation_state IN ('valid', 'stale', 'failed')", name="validation_state_allowed"
        ),
        sa.CheckConstraint(
            "evidence_quality IN ('text', 'table', 'ocr', 'manual')", name="quality_allowed"
        ),
        sa.ForeignKeyConstraint(
            ["rule_id"], ["rule.id"], name="fk_rule_evidence_rule_id_rule", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["page_run_id"],
            ["extraction_run.id"],
            name="fk_rule_evidence_page_run_id_extraction_run",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["document_version.id"],
            name="fk_rule_evidence_version_id_document_version",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_rule_evidence"),
    )
    op.create_index("ix_rule_evidence_rule", "rule_evidence", ["rule_id"])
    op.create_index(
        "ix_rule_evidence_version_page", "rule_evidence", ["version_id", "page_no"]
    )


def downgrade() -> None:
    op.drop_index("ix_rule_evidence_version_page", table_name="rule_evidence")
    op.drop_index("ix_rule_evidence_rule", table_name="rule_evidence")
    op.drop_table("rule_evidence")

    op.drop_index("ix_rule_candidate_version", table_name="rule_candidate")
    op.drop_table("rule_candidate")

    op.drop_index("ix_rule_document", table_name="rule")
    op.drop_index("ix_rule_status", table_name="rule")
    op.drop_index("ix_rule_version", table_name="rule")
    op.drop_table("rule")

    op.drop_index("ix_rule_run_version", table_name="rule_extraction_run")
    op.drop_table("rule_extraction_run")
