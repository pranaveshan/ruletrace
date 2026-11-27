"""Administrator audit-log schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class AuditEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    occurred_at: datetime
    actor_type: str
    actor_ref: str
    action: str
    target_type: str
    target_id: uuid.UUID | None
    source_id: uuid.UUID | None
    changes: dict[str, Any]
    reason: str | None
    request_id: str | None
    prev_hash: str | None
    event_hash: str


class AuditEventListResponse(BaseModel):
    items: list[AuditEventRead]
    total: int
    limit: int
    offset: int
