"""Applicant-owned profiles and impact assessments.

Ownership is enforced by ``owner_ref``; another account's profile or assessment is
reported as not found rather than forbidden, so ids cannot be enumerated.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.db import get_db_session
from app.core.rate_limit import rate_limit
from app.core.security import UserPrincipal, get_current_user
from app.modules.impact import service
from app.modules.impact.schemas import (
    AssessmentRequest,
    ImpactAssessmentListResponse,
    ImpactAssessmentRead,
    ProfileCorrection,
    ProfileCreate,
    ProfileListResponse,
    ProfileRead,
)

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_db_session)]
CurrentUser = Annotated[UserPrincipal, Depends(get_current_user)]
PortalRateLimit = Annotated[None, Depends(rate_limit("portal", "portal_rate_limit_per_minute"))]
ImpactRateLimit = Annotated[None, Depends(rate_limit("impact", "impact_rate_limit_per_minute"))]


@router.post(
    "/portal/profiles",
    response_model=ProfileRead,
    status_code=status.HTTP_201_CREATED,
    summary="Save a minimal profile for the current account",
)
def create_profile(
    payload: ProfileCreate,
    session: SessionDep,
    current: CurrentUser,
    _: PortalRateLimit,
) -> ProfileRead:
    profile = service.create_profile(
        session,
        _principal(current),
        payload,
        owner_ref=service.owner_ref_for_user(current.user_id),
    )
    return ProfileRead.model_validate(profile)


def _principal(current: UserPrincipal):
    from app.core.security import AdminPrincipal

    return AdminPrincipal(actor_type="user", actor_ref=current.actor_ref)


@router.get(
    "/portal/profiles",
    response_model=ProfileListResponse,
    summary="List the current account's profiles",
)
def list_profiles(
    session: SessionDep,
    current: CurrentUser,
    _: PortalRateLimit,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> ProfileListResponse:
    items, total = service.list_profiles(
        session,
        owner_ref=service.owner_ref_for_user(current.user_id),
        limit=limit,
        offset=offset,
    )
    return ProfileListResponse(
        items=[ProfileRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/portal/profiles/{profile_id}",
    response_model=ProfileRead,
    summary="Read one of the current account's profiles",
)
def get_profile(
    profile_id: uuid.UUID,
    session: SessionDep,
    current: CurrentUser,
    _: PortalRateLimit,
) -> ProfileRead:
    profile = service.get_owned_profile_or_404(
        session, profile_id, service.owner_ref_for_user(current.user_id)
    )
    return ProfileRead.model_validate(profile)


@router.patch(
    "/portal/profiles/{profile_id}",
    response_model=ProfileRead,
    summary="Correct the current account's declared information",
)
def correct_profile(
    profile_id: uuid.UUID,
    payload: ProfileCorrection,
    session: SessionDep,
    current: CurrentUser,
    _: PortalRateLimit,
) -> ProfileRead:
    owner_ref = service.owner_ref_for_user(current.user_id)
    service.get_owned_profile_or_404(session, profile_id, owner_ref)
    profile = service.correct_profile(session, _principal(current), profile_id, payload)
    return ProfileRead.model_validate(profile)


@router.delete(
    "/portal/profiles/{profile_id}",
    response_model=ProfileRead,
    summary="Withdraw consent and delete the current account's profile",
)
def delete_profile(
    profile_id: uuid.UUID,
    session: SessionDep,
    current: CurrentUser,
    _: PortalRateLimit,
) -> ProfileRead:
    owner_ref = service.owner_ref_for_user(current.user_id)
    service.get_owned_profile_or_404(session, profile_id, owner_ref)
    profile = service.delete_profile(session, _principal(current), profile_id)
    return ProfileRead.model_validate(profile)


@router.post(
    "/portal/impact-assessments",
    response_model=ImpactAssessmentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Run an impact assessment for the current account",
)
def create_assessment(
    payload: AssessmentRequest,
    session: SessionDep,
    current: CurrentUser,
    _: ImpactRateLimit,
) -> ImpactAssessmentRead:
    owner_ref = service.owner_ref_for_user(current.user_id)
    service.get_owned_profile_or_404(session, payload.profile_id, owner_ref)
    assessment = service.create_assessment(
        session, _principal(current), payload, published_only=True
    )
    return service.build_assessment_read(session, assessment)


@router.get(
    "/portal/impact-assessments",
    response_model=ImpactAssessmentListResponse,
    summary="Assessment history for the current account",
)
def list_assessments(
    session: SessionDep,
    current: CurrentUser,
    _: PortalRateLimit,
    change_set_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> ImpactAssessmentListResponse:
    items, total = service.list_assessments(
        session,
        change_set_id=change_set_id,
        owner_ref=service.owner_ref_for_user(current.user_id),
        limit=limit,
        offset=offset,
    )
    return ImpactAssessmentListResponse(
        items=[service.build_assessment_read(session, item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/portal/impact-assessments/{assessment_id}",
    response_model=ImpactAssessmentRead,
    summary="Read one of the current account's assessments",
)
def get_assessment(
    assessment_id: uuid.UUID,
    session: SessionDep,
    current: CurrentUser,
    _: PortalRateLimit,
) -> ImpactAssessmentRead:
    assessment = service.get_owned_assessment_or_404(
        session, assessment_id, service.owner_ref_for_user(current.user_id)
    )
    return service.build_assessment_read(session, assessment)
