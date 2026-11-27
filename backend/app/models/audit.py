"""Append-only audit trail with a hash chain.

Each event's hash covers the previous event hash plus the event payload. A unique
constraint on ``prev_hash`` makes a fork impossible: two concurrent writers that
read the same head cannot both commit, so the chain stays linear (a loser retries
at the client level rather than silently branching).

The chain is global across targets so a single verification pass covers the whole
registry. ``source_id`` is denormalised for fast per-source queries and is
deliberately not a foreign key: deleting a source must never erase its history.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import BigInteger, DateTime, Integer, String, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import JSON

from app.models.base import Base


def normalize_timestamp(value: datetime) -> str:
    """Canonical UTC ISO-8601 string used inside the event hash."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


def compute_event_hash(
    *,
    prev_hash: str | None,
    occurred_at: datetime,
    actor_type: str,
    actor_ref: str,
    action: str,
    target_type: str,
    target_id: uuid.UUID | None,
    source_id: uuid.UUID | None,
    changes: dict[str, Any],
    reason: str | None,
    request_id: str | None,
) -> str:
    payload = {
        "prev_hash": prev_hash,
        "occurred_at": normalize_timestamp(occurred_at),
        "actor_type": actor_type,
        "actor_ref": actor_ref,
        "action": action,
        "target_type": target_type,
        "target_id": str(target_id) if target_id else None,
        "source_id": str(source_id) if source_id else None,
        "changes": changes,
        "reason": reason,
        "request_id": request_id,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class AuditEvent(Base):
    __tablename__ = "audit_event"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    actor_type: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_ref: Mapped[str] = mapped_column(String(120), nullable=False)
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    target_type: Mapped[str] = mapped_column(String(30), nullable=False)
    target_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    source_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), index=True)
    changes: Mapped[dict[str, Any]] = mapped_column(
        JSONB(astext_type=Text()).with_variant(JSON(), "sqlite"),
        nullable=False,
        default=dict,
    )
    reason: Mapped[str | None] = mapped_column(Text)
    request_id: Mapped[str | None] = mapped_column(String(64))
    prev_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
