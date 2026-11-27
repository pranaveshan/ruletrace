"""Legal document acceptance records.

Revision ID: 0009_legal_acceptance
Revises: 0008_scheme_review
Create Date: 2026-11-27
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009_legal_acceptance"
down_revision: str | None = "0008_scheme_review"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "legal_acceptance",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document", sa.String(length=40), nullable=False),
        sa.Column("document_version", sa.String(length=40), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False, server_default="registration"),
        sa.Column(
            "accepted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app_user.id"],
            name="fk_legal_acceptance_user_id_app_user",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_legal_acceptance"),
        sa.UniqueConstraint(
            "user_id", "document", "document_version", name="uq_legal_acceptance_user_document"
        ),
    )
    op.create_index(
        "ix_legal_acceptance_user", "legal_acceptance", ["user_id", "accepted_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_legal_acceptance_user", table_name="legal_acceptance")
    op.drop_table("legal_acceptance")
