"""Recorded acceptance of legal documents.

One row per account, document and document version. Rows are immutable: accepting
a newer version adds a row rather than rewriting the earlier acceptance.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class LegalAcceptance(Base):
    __tablename__ = "legal_acceptance"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "document", "document_version", name="uq_legal_acceptance_user_document"
        ),
        Index("ix_legal_acceptance_user", "user_id", "accepted_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False
    )
    document: Mapped[str] = mapped_column(String(40), nullable=False)
    document_version: Mapped[str] = mapped_column(String(40), nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="registration")
    accepted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
