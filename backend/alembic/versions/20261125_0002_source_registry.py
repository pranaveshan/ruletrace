"""Official source registry: source states, schemes, audit chain.

Revision ID: 0002_source_registry
Revises: 0001_initial
Create Date: 2026-11-25

Legacy source rows are moved to ``review_required`` rather than carried over as
enabled: the new approval gate requires an explicit administrator approval, robots
review and terms note, and the migration must not fabricate those.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_source_registry"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SOURCE_TYPES = (
    "'notification_portal', 'scholarship_portal', 'department_website', "
    "'gazette', 'institution_website', 'other'"
)


def upgrade() -> None:
    op.create_table(
        "scheme",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scheme_key", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=300), nullable=False),
        sa.Column("administering_body", sa.String(length=300), nullable=False),
        sa.Column("level", sa.String(length=20), nullable=False),
        sa.Column("state_code", sa.String(length=8), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="unknown"),
        sa.Column("is_fictional", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "level IN ('central', 'state', 'ut', 'institution')",
            name="level_allowed",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'discontinued', 'unknown')",
            name="status_allowed",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_scheme"),
        sa.UniqueConstraint("scheme_key", name="uq_scheme_scheme_key"),
    )

    op.create_table(
        "audit_event",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actor_type", sa.String(length=20), nullable=False),
        sa.Column("actor_ref", sa.String(length=120), nullable=False),
        sa.Column("action", sa.String(length=60), nullable=False),
        sa.Column("target_type", sa.String(length=30), nullable=False),
        sa.Column("target_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "changes",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("prev_hash", sa.String(length=64), nullable=True),
        sa.Column("event_hash", sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_audit_event"),
        sa.UniqueConstraint("prev_hash", name="uq_audit_event_prev_hash"),
        sa.UniqueConstraint("event_hash", name="uq_audit_event_event_hash"),
    )
    op.create_index("ix_audit_event_source_id", "audit_event", ["source_id"])
    op.create_index(
        "ix_audit_event_target", "audit_event", ["target_type", "target_id"]
    )

    # New registry columns. Legacy rows become review_required (drop is_active).
    op.add_column(
        "source",
        sa.Column("source_type", sa.String(length=32), nullable=False, server_default="other"),
    )
    op.add_column(
        "source",
        sa.Column(
            "monitoring_status",
            sa.String(length=20),
            nullable=False,
            server_default="review_required",
        ),
    )
    op.add_column(
        "source",
        sa.Column("is_fictional", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("source", sa.Column("approved_by_ref", sa.String(length=120), nullable=True))
    op.add_column("source", sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "source",
        sa.Column("last_observed_document_sha256", sa.String(length=64), nullable=True),
    )

    op.alter_column("source", "publisher", new_column_name="issuing_authority")
    op.alter_column(
        "source", "poll_cadence_minutes", new_column_name="monitoring_interval_minutes"
    )
    op.alter_column("source", "last_checked_at", new_column_name="last_successful_check_at")
    op.alter_column("source", "tos_notes", new_column_name="terms_review_notes")

    # Base names: Alembic applies the metadata naming convention to drop_constraint,
    # so a fully-prefixed name would render as ck_source_ck_source_...
    op.drop_constraint("active_requires_policy_review", "source", type_="check")
    op.drop_constraint("poll_cadence_range", "source", type_="check")
    op.drop_column("source", "is_active")

    op.execute(
        "ALTER TABLE source ADD CONSTRAINT ck_source_source_type_allowed "
        f"CHECK (source_type IN ({SOURCE_TYPES}))"
    )
    op.execute(
        "ALTER TABLE source ADD CONSTRAINT ck_source_monitoring_status_allowed "
        "CHECK (monitoring_status IN ('enabled', 'disabled', 'review_required'))"
    )
    op.execute(
        "ALTER TABLE source ADD CONSTRAINT ck_source_monitoring_interval_range "
        "CHECK (monitoring_interval_minutes BETWEEN 30 AND 10080)"
    )
    op.execute(
        "ALTER TABLE source ADD CONSTRAINT ck_source_document_hash_length "
        "CHECK (last_observed_document_sha256 IS NULL "
        "OR length(last_observed_document_sha256) = 64)"
    )
    op.execute(
        "ALTER TABLE source ADD CONSTRAINT ck_source_enabled_requires_approval "
        "CHECK (monitoring_status <> 'enabled' OR ("
        "approved_at IS NOT NULL "
        "AND robots_policy_reviewed_at IS NOT NULL "
        "AND terms_review_notes IS NOT NULL "
        "AND length(trim(terms_review_notes)) > 0))"
    )

    op.create_index("ix_source_monitoring_status", "source", ["monitoring_status"])
    op.create_index("ix_source_source_type", "source", ["source_type"])

    op.create_table(
        "source_scheme",
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scheme_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "linked_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["source_id"], ["source.id"], name="fk_source_scheme_source_id_source", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["scheme_id"], ["scheme.id"], name="fk_source_scheme_scheme_id_scheme", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("source_id", "scheme_id", name="pk_source_scheme"),
    )


def downgrade() -> None:
    op.drop_table("source_scheme")

    op.drop_index("ix_source_source_type", table_name="source")
    op.drop_index("ix_source_monitoring_status", table_name="source")

    for constraint in (
        "ck_source_enabled_requires_approval",
        "ck_source_document_hash_length",
        "ck_source_monitoring_interval_range",
        "ck_source_monitoring_status_allowed",
        "ck_source_source_type_allowed",
    ):
        op.execute(f"ALTER TABLE source DROP CONSTRAINT {constraint}")

    op.add_column(
        "source",
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.execute("UPDATE source SET is_active = (monitoring_status = 'enabled')")

    op.alter_column("source", "issuing_authority", new_column_name="publisher")
    op.alter_column(
        "source", "monitoring_interval_minutes", new_column_name="poll_cadence_minutes"
    )
    op.alter_column(
        "source", "last_successful_check_at", new_column_name="last_checked_at"
    )
    op.alter_column("source", "terms_review_notes", new_column_name="tos_notes")

    op.drop_column("source", "last_observed_document_sha256")
    op.drop_column("source", "approved_at")
    op.drop_column("source", "approved_by_ref")
    op.drop_column("source", "is_fictional")
    op.drop_column("source", "monitoring_status")
    op.drop_column("source", "source_type")

    op.execute(
        "ALTER TABLE source ADD CONSTRAINT ck_source_poll_cadence_range "
        "CHECK (poll_cadence_minutes BETWEEN 30 AND 10080)"
    )
    op.execute(
        "ALTER TABLE source ADD CONSTRAINT ck_source_active_requires_policy_review "
        "CHECK (is_active = false OR (trust_tier IN ('T1','T2','T3') "
        "AND robots_policy_reviewed_at IS NOT NULL))"
    )

    op.drop_index("ix_audit_event_target", table_name="audit_event")
    op.drop_index("ix_audit_event_source_id", table_name="audit_event")
    op.drop_table("audit_event")
    op.drop_table("scheme")
