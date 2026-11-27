"""Scholarship scheme identity.

A scheme is descriptive only: it groups documents and sources. No eligibility
rule or applicant data is stored here.

The lifecycle ``status`` (active/discontinued/unknown) is separate from the
editorial ``review_status``. A scheme can stay active in the real world while its
registry record is pending review or has been overturned by a reviewer.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin

REVIEW_STATUSES = ("pending_review", "approved", "overturned")


class Scheme(TimestampMixin, Base):
    __tablename__ = "scheme"
    __table_args__ = (
        CheckConstraint(
            "level IN ('central', 'state', 'ut', 'institution')",
            name="level_allowed",
        ),
        CheckConstraint(
            "status IN ('active', 'discontinued', 'unknown')",
            name="status_allowed",
        ),
        CheckConstraint(
            "review_status IN ('pending_review', 'approved', 'overturned')",
            name="review_status_allowed",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    scheme_key: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    administering_body: Mapped[str] = mapped_column(String(300), nullable=False)
    level: Mapped[str] = mapped_column(String(20), nullable=False)
    state_code: Mapped[str | None] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    is_fictional: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Editorial review of the registry record. Reviewer identity is always taken
    # from the authenticated principal, never from a request payload.
    review_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending_review",
        server_default="pending_review",
        index=True,
    )
    previous_review_status: Mapped[str | None] = mapped_column(String(20))
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_by_ref: Mapped[str | None] = mapped_column(String(120))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
