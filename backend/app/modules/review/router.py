"""Administrator endpoints for scheme review decisions.

The scheme's lifecycle ``status`` is untouched here; this router only moves the
editorial ``review_status`` and records who decided, when, and why.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.db import get_db_session
from app.core.security import AdminPrincipal, require_admin
from app.modules.review import service
from app.modules.review.schemas import (
    SchemeDecisionRead,
    SchemeReviewHistoryResponse,
    SchemeReviewRead,
    SchemeReviewRequest,
    SchemeReviewResponse,
)

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_db_session)]
AdminDep = Annotated[AdminPrincipal, Depends(require_admin)]


@router.post(
    "/schemes/{scheme_id}/review",
    response_model=SchemeReviewResponse,
    summary="Approve or overturn a scheme's registry review",
)
def review_scheme(
    scheme_id: uuid.UUID,
    payload: SchemeReviewRequest,
    session: SessionDep,
    principal: AdminDep,
) -> SchemeReviewResponse:
    scheme, event = service.review_scheme(session, principal, scheme_id, payload)
    return SchemeReviewResponse(
        scheme=SchemeReviewRead.model_validate(scheme),
        decision=payload.decision,
        audit_event_id=event.id,
    )


@router.get(
    "/schemes/{scheme_id}/reviews",
    response_model=SchemeReviewHistoryResponse,
    summary="Review history for a scheme",
)
def scheme_reviews(
    scheme_id: uuid.UUID,
    session: SessionDep,
    _: AdminDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> SchemeReviewHistoryResponse:
    scheme, events = service.list_decisions(session, scheme_id, limit=limit)
    return SchemeReviewHistoryResponse(
        scheme_id=scheme.id,
        review_status=scheme.review_status,
        items=[SchemeDecisionRead.model_validate(event) for event in events],
    )
