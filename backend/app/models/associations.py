"""Association between official sources and the schemes they publish about."""

from __future__ import annotations

from sqlalchemy import Column, DateTime, ForeignKey, Table, Uuid, func

from app.models.base import Base

source_scheme = Table(
    "source_scheme",
    Base.metadata,
    Column(
        "source_id",
        Uuid(as_uuid=True),
        ForeignKey("source.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "scheme_id",
        Uuid(as_uuid=True),
        ForeignKey("scheme.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("linked_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
)
