"""Request and response schemas for scheme review decisions."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ReviewStatus = Literal["pending_review", "approved", "overturned"]
ReviewDecision = Literal["approve", "overturn"]


class SchemeReviewRequest(BaseModel):
    """A reviewer decision. Unknown fields (including reviewer identity) are rejected."""

    model_config = ConfigDict(extra="forbid")

    decision: ReviewDecision
    reason: Annotated[str, Field(min_length=10, max_length=2000)]
    # Optional optimistic guard supplied by the client with the status it displayed.
    expected_review_status: ReviewStatus | None = None


class SchemeReviewRead(BaseModel):
    """The scheme record as it stands after (or at) a review decision."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    scheme_key: str
    name: str
    administering_body: str
    level: str
    state_code: str | None
    status: str
    is_fictional: bool
    review_status: str
    previous_review_status: str | None
    review_note: str | None
    reviewed_by_ref: str | None
    reviewed_at: datetime | None


class SchemeDecisionRead(BaseModel):
    """One review decision, projected from the append-only audit chain."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    occurred_at: datetime
    actor_type: str
    actor_ref: str
    action: str
    reason: str | None
    changes: dict[str, Any]


class SchemeReviewResponse(BaseModel):
    scheme: SchemeReviewRead
    decision: ReviewDecision
    audit_event_id: int


class SchemeReviewHistoryResponse(BaseModel):
    scheme_id: uuid.UUID
    review_status: str
    items: list[SchemeDecisionRead]
