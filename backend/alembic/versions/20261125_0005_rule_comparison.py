"""Rule-version comparison: typed change sets and change records.

Revision ID: 0005_rule_comparison
Revises: 0004_rule_extraction
Create Date: 2026-11-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_rule_comparison"
down_revision: str | None = "0004_rule_extraction"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHANGE_TYPES = (
    "'requirement_added', 'requirement_removed', 'threshold_changed', 'deadline_changed', "
    "'document_requirement_added', 'document_requirement_removed', "
    "'document_requirement_changed', 'course_changed', 'education_condition_changed', "
    "'benefit_amount_changed', 'effective_date_changed', 'operator_changed', "
    "'enum_set_changed', 'category_changed', 'institution_changed', 'subject_changed', "
    "'modality_changed', 'scope_changed', 'logic_changed', 'exception_added', "
    "'exception_removed', 'editorial_change', 'alignment_unconfirmed', 'unparsed_change'"
)


def upgrade() -> None:
    op.create_table(
        "rule_change_set",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("from_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("to_version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scheme_key", sa.String(length=80), nullable=True),
        sa.Column("diff_pipeline_version", sa.String(length=40), nullable=False),
        sa.Column("config_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("alignment_method", sa.String(length=20), nullable=False),
        sa.Column(
            "counts",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "has_substantive_change", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("requires_review", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("blocked_reason", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
        ),
        sa.CheckConstraint("status IN ('draft', 'blocked', 'reviewed')", name="status_allowed"),
        sa.CheckConstraint(
            "alignment_method IN ('structured_key', 'similarity', 'mixed')",
            name="alignment_method_allowed",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["document.id"],
            name="fk_change_set_document_id_document",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["from_version_id"],
            ["document_version.id"],
            name="fk_change_set_from_version_id_document_version",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["to_version_id"],
            ["document_version.id"],
            name="fk_change_set_to_version_id_document_version",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_rule_change_set"),
        sa.UniqueConstraint(
            "from_version_id", "to_version_id", "config_hash", name="uq_change_set_pair_config"
        ),
    )
    op.create_index(
        "ix_change_set_document", "rule_change_set", ["document_id", "created_at"]
    )
    op.create_index("ix_change_set_status", "rule_change_set", ["status", "created_at"])

    op.create_table(
        "rule_change",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("change_set_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("change_key", sa.String(length=200), nullable=False),
        sa.Column("change_type", sa.String(length=40), nullable=False),
        sa.Column("dimension", sa.String(length=40), nullable=False),
        sa.Column("concept_key", sa.String(length=80), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False),
        sa.Column("before_rule_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("after_rule_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("before_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("after_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("old_value", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("new_value", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "old_evidence",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "new_evidence",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("before_quote", sa.Text(), nullable=True),
        sa.Column("after_quote", sa.Text(), nullable=True),
        sa.Column("before_page_no", sa.Integer(), nullable=True),
        sa.Column("after_page_no", sa.Integer(), nullable=True),
        sa.Column("effective_date", sa.Date(), nullable=True),
        sa.Column(
            "effective_date_status",
            sa.String(length=20),
            nullable=False,
            server_default="unknown",
        ),
        sa.Column("confidence", sa.Numeric(4, 3), nullable=False),
        sa.Column(
            "verification_status",
            sa.String(length=20),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("direction", sa.String(length=20), nullable=False, server_default="unknown"),
        sa.Column("direction_basis", sa.String(length=120), nullable=True),
        sa.Column("severity", sa.String(length=20), nullable=False, server_default="medium"),
        sa.Column("substantive", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "ambiguity_flags",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by_ref", sa.String(length=120), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
        ),
        sa.CheckConstraint(f"change_type IN ({CHANGE_TYPES})", name="change_type_allowed"),
        sa.CheckConstraint(
            "verification_status IN ('pending', 'needs_review', 'verified', 'rejected')",
            name="verification_status_allowed",
        ),
        sa.CheckConstraint(
            "direction IN ('tightened', 'relaxed', 'neutral', 'unknown')",
            name="direction_allowed",
        ),
        sa.CheckConstraint(
            "severity IN ('info', 'low', 'medium', 'high', 'critical')",
            name="severity_allowed",
        ),
        sa.CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence_range"),
        sa.ForeignKeyConstraint(
            ["change_set_id"],
            ["rule_change_set.id"],
            name="fk_rule_change_change_set_id_rule_change_set",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["before_rule_id"], ["rule.id"], name="fk_rule_change_before_rule_id_rule", ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["after_rule_id"], ["rule.id"], name="fk_rule_change_after_rule_id_rule", ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_rule_change"),
        sa.UniqueConstraint("change_set_id", "change_key", name="uq_rule_change_key"),
    )
    op.create_index("ix_rule_change_set", "rule_change", ["change_set_id"])
    op.create_index(
        "ix_rule_change_status", "rule_change", ["verification_status", "direction"]
    )


def downgrade() -> None:
    op.drop_index("ix_rule_change_status", table_name="rule_change")
    op.drop_index("ix_rule_change_set", table_name="rule_change")
    op.drop_table("rule_change")

    op.drop_index("ix_change_set_status", table_name="rule_change_set")
    op.drop_index("ix_change_set_document", table_name="rule_change_set")
    op.drop_table("rule_change_set")
