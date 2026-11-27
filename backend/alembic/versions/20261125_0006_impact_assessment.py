"""Applicant impact assessment: profiles, saved scholarships, assessments.

Revision ID: 0006_impact_assessment
Revises: 0005_rule_comparison
Create Date: 2026-11-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_impact_assessment"
down_revision: str | None = "0005_rule_comparison"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JSONB = postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    op.create_table(
        "applicant_profile",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_ref", sa.String(length=120), nullable=True),
        sa.Column("facts", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column(
            "facts_schema_version",
            sa.String(length=40),
            nullable=False,
            server_default="impact-facts-v1",
        ),
        sa.Column("facts_hash", sa.String(length=64), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=True),
        sa.Column("consent_version", sa.String(length=40), nullable=False),
        sa.Column("consented_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
        ),
        sa.CheckConstraint(
            "deleted_at IS NULL OR deleted_at >= created_at", name="deleted_after_created"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_applicant_profile"),
    )
    op.create_index(
        "ix_applicant_profile_owner", "applicant_profile", ["owner_ref", "created_at"]
    )

    op.create_table(
        "saved_scholarship",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scheme_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("change_set_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("label", sa.String(length=200), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
        ),
        sa.CheckConstraint(
            "scheme_id IS NOT NULL OR change_set_id IS NOT NULL", name="target_required"
        ),
        sa.ForeignKeyConstraint(
            ["profile_id"],
            ["applicant_profile.id"],
            name="fk_saved_scholarship_profile_id_applicant_profile",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["scheme_id"], ["scheme.id"], name="fk_saved_scholarship_scheme_id_scheme", ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["change_set_id"],
            ["rule_change_set.id"],
            name="fk_saved_scholarship_change_set_id_rule_change_set",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_saved_scholarship"),
        sa.UniqueConstraint(
            "profile_id", "scheme_id", "change_set_id", name="uq_saved_scholarship_target"
        ),
    )
    op.create_index(
        "ix_saved_scholarship_profile", "saved_scholarship", ["profile_id", "created_at"]
    )

    op.create_table(
        "impact_assessment",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("change_set_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("profile_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("saved_scholarship_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("outcome_class", sa.String(length=40), nullable=False),
        sa.Column("outcome", sa.String(length=40), nullable=False),
        sa.Column("requires_review", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("outcome_label", sa.Text(), nullable=False),
        sa.Column("outcome_reason", sa.Text(), nullable=False),
        sa.Column("methodology_version", sa.String(length=40), nullable=False),
        sa.Column("profile_snapshot_hash", sa.String(length=64), nullable=False),
        sa.Column("input_hash", sa.String(length=64), nullable=False),
        sa.Column("facts_used", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column(
            "affected_rule_change_ids", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        sa.Column("unknowns", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column(
            "unchanged_context", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        sa.Column("affected_changes", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("next_steps", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("scope_note", sa.Text(), nullable=False),
        sa.Column("official_source_url", sa.Text(), nullable=True),
        sa.Column("disclaimer", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("explanation_provider", sa.String(length=80), nullable=False),
        sa.Column("rules_evaluated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rules_unknown", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
        ),
        sa.CheckConstraint(
            "outcome_class IN ('potentially_affected_adverse', 'potentially_affected_favourable', "
            "'possibly_affected', 'likely_unaffected', 'undetermined')",
            name="outcome_class_allowed",
        ),
        sa.CheckConstraint(
            "outcome IN ('potentially_affected', 'no_identified_impact', "
            "'insufficient_information', 'requires_human_review')",
            name="outcome_allowed",
        ),
        sa.CheckConstraint("rules_evaluated >= 0", name="rules_evaluated_non_negative"),
        sa.CheckConstraint("rules_unknown >= 0", name="rules_unknown_non_negative"),
        sa.ForeignKeyConstraint(
            ["change_set_id"],
            ["rule_change_set.id"],
            name="fk_impact_assessment_change_set_id_rule_change_set",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["profile_id"],
            ["applicant_profile.id"],
            name="fk_impact_assessment_profile_id_applicant_profile",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["saved_scholarship_id"],
            ["saved_scholarship.id"],
            name="fk_impact_assessment_saved_scholarship_id_saved_scholarship",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_impact_assessment"),
    )
    op.create_index(
        "ix_impact_assessment_change", "impact_assessment", ["change_set_id", "outcome_class"]
    )
    op.create_index(
        "ix_impact_assessment_profile", "impact_assessment", ["profile_id", "created_at"]
    )

    op.create_table(
        "impact_factor",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assessment_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("rule_change_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("fact_key", sa.String(length=120), nullable=True),
        sa.Column("evaluation_before", sa.String(length=20), nullable=False),
        sa.Column("evaluation_after", sa.String(length=20), nullable=False),
        sa.Column("contribution", sa.String(length=20), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
        ),
        sa.CheckConstraint(
            "evaluation_before IN ('true', 'false', 'unknown', 'not_evaluated')",
            name="before_allowed",
        ),
        sa.CheckConstraint(
            "evaluation_after IN ('true', 'false', 'unknown', 'not_evaluated')",
            name="after_allowed",
        ),
        sa.CheckConstraint(
            "contribution IN ('primary', 'contributing', 'contextual', 'unknown_source')",
            name="contribution_allowed",
        ),
        sa.ForeignKeyConstraint(
            ["assessment_id"],
            ["impact_assessment.id"],
            name="fk_impact_factor_assessment_id_impact_assessment",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["rule_change_id"],
            ["rule_change.id"],
            name="fk_impact_factor_rule_change_id_rule_change",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_impact_factor"),
    )
    op.create_index("ix_impact_factor_assessment", "impact_factor", ["assessment_id"])


def downgrade() -> None:
    op.drop_index("ix_impact_factor_assessment", table_name="impact_factor")
    op.drop_table("impact_factor")

    op.drop_index("ix_impact_assessment_profile", table_name="impact_assessment")
    op.drop_index("ix_impact_assessment_change", table_name="impact_assessment")
    op.drop_table("impact_assessment")

    op.drop_index("ix_saved_scholarship_profile", table_name="saved_scholarship")
    op.drop_table("saved_scholarship")

    op.drop_index("ix_applicant_profile_owner", table_name="applicant_profile")
    op.drop_table("applicant_profile")
