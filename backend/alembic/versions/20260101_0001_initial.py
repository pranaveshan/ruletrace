"""Initial foundation tables: reviewer accounts and the official source registry.

Revision ID: 0001_initial
Revises:
Create Date: 2026-01-01

This migration deliberately creates only the identity and source-registry
foundation described in database-design.md. Document, rule, change and impact
tables are added with the modules that own them.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLES = (
    "'intake_operator', 'extractor_reviewer', 'verifier', "
    "'publisher', 'admin', 'reader'"
)


def upgrade() -> None:
    op.create_table(
        "app_user",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subject_id", sa.String(length=255), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("display_name", sa.String(length=200), nullable=True),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("mfa_required", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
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
        sa.CheckConstraint(f"role IN ({ROLES})", name="role_allowed"),
        sa.PrimaryKeyConstraint("id", name="pk_app_user"),
        sa.UniqueConstraint("email", name="uq_app_user_email"),
        sa.UniqueConstraint("subject_id", name="uq_app_user_subject_id"),
    )
    op.create_index("ix_app_user_role", "app_user", ["role"], unique=False)

    op.create_table(
        "source",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("name", sa.String(length=300), nullable=False),
        sa.Column("publisher", sa.String(length=300), nullable=False),
        sa.Column("jurisdiction_level", sa.String(length=20), nullable=False),
        sa.Column("state_code", sa.String(length=8), nullable=True),
        sa.Column("trust_tier", sa.String(length=2), nullable=False),
        sa.Column("base_url", sa.Text(), nullable=False),
        sa.Column(
            "allowed_domains",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
        sa.Column("discovery_mode", sa.String(length=20), nullable=False),
        sa.Column(
            "listing_urls",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("poll_cadence_minutes", sa.Integer(), nullable=False, server_default="720"),
        sa.Column("max_concurrency", sa.SmallInteger(), nullable=False, server_default="1"),
        sa.Column(
            "allowed_content_types",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{application/pdf,text/html}'::text[]"),
        ),
        sa.Column("robots_policy_reviewed_at", sa.Date(), nullable=True),
        sa.Column("tos_notes", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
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
            "trust_tier IN ('T1', 'T2', 'T3')",
            name="trust_tier_allowed",
        ),
        sa.CheckConstraint(
            "jurisdiction_level IN ('central', 'state', 'ut', 'institution')",
            name="jurisdiction_level_allowed",
        ),
        sa.CheckConstraint(
            "discovery_mode IN ('listing_page', 'sitemap', 'manual_url', 'feed')",
            name="discovery_mode_allowed",
        ),
        sa.CheckConstraint(
            "poll_cadence_minutes BETWEEN 30 AND 10080",
            name="poll_cadence_range",
        ),
        sa.CheckConstraint(
            "is_active = false OR (trust_tier IN ('T1','T2','T3') "
            "AND robots_policy_reviewed_at IS NOT NULL)",
            name="active_requires_policy_review",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["app_user.id"],
            name="fk_source_created_by_app_user",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_source"),
        sa.UniqueConstraint("slug", name="uq_source_slug"),
    )
    op.create_index("ix_source_is_active", "source", ["is_active"], unique=False)
    op.create_index(
        "ix_source_jurisdiction",
        "source",
        ["jurisdiction_level", "state_code"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_source_jurisdiction", table_name="source")
    op.drop_index("ix_source_is_active", table_name="source")
    op.drop_table("source")
    op.drop_index("ix_app_user_role", table_name="app_user")
    op.drop_table("app_user")
