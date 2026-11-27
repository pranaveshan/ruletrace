"""Scheme review decisions: review state, reviewer identity and prior decision.

Revision ID: 0008_scheme_review
Revises: 0007_api_surface
Create Date: 2026-11-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_scheme_review"
down_revision: str | None = "0007_api_surface"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Existing registry records start as pending review: no scheme has a recorded
    # reviewer decision yet, so nothing is silently assumed to be approved.
    op.add_column(
        "scheme",
        sa.Column(
            "review_status",
            sa.String(length=20),
            nullable=False,
            server_default="pending_review",
        ),
    )
    op.add_column("scheme", sa.Column("previous_review_status", sa.String(length=20), nullable=True))
    op.add_column("scheme", sa.Column("review_note", sa.Text(), nullable=True))
    op.add_column("scheme", sa.Column("reviewed_by_ref", sa.String(length=120), nullable=True))
    op.add_column("scheme", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        "review_status_allowed",
        "scheme",
        "review_status IN ('pending_review', 'approved', 'overturned')",
    )
    op.create_index("ix_scheme_review_status", "scheme", ["review_status"])


def downgrade() -> None:
    op.drop_index("ix_scheme_review_status", table_name="scheme")
    op.drop_constraint("ck_scheme_review_status_allowed", "scheme", type_="check")
    op.drop_column("scheme", "reviewed_at")
    op.drop_column("scheme", "reviewed_by_ref")
    op.drop_column("scheme", "review_note")
    op.drop_column("scheme", "previous_review_status")
    op.drop_column("scheme", "review_status")
