"""Applicant profile and impact-assessment endpoints.

Profiles and assessments are administrator-gated until the applicant OIDC surface
described in the architecture exists. No response here contains an eligibility
verdict, and every assessment carries a mandatory disclaimer and scope note.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.db import get_db_session
from app.core.security import AdminPrincipal, require_admin
from app.modules.impact import service
from app.modules.impact.schemas import (
    AssessmentRequest,
    ImpactAssessmentListResponse,
    ImpactAssessmentRead,
    MethodologyRead,
    ProfileCorrection,
    ProfileCreate,
    ProfileListResponse,
    ProfileRead,
    SavedScholarshipCreate,
    SavedScholarshipRead,
)

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_db_session)]
AdminDep = Annotated[AdminPrincipal, Depends(require_admin)]


@router.get(
    "/impact/methodology",
    response_model=MethodologyRead,
    summary="How impact classes are computed (no eligibility determination)",
)
def get_methodology(response: Response) -> MethodologyRead:
    response.headers["Cache-Control"] = "public, max-age=3600"
    return MethodologyRead(**service.methodology())


@router.post(
    "/profiles",
    response_model=ProfileRead,
    status_code=status.HTTP_201_CREATED,
    summary="Save a minimal, consented applicant profile",
)
def create_profile(
    request: Request,
    payload: ProfileCreate,
    session: SessionDep,
    principal: AdminDep,
) -> ProfileRead:
    profile = service.create_profile(session, principal, payload)
    return ProfileRead.model_validate(profile)


@router.get("/profiles", response_model=ProfileListResponse, summary="List saved profiles")
def list_profiles(
    session: SessionDep,
    _: AdminDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> ProfileListResponse:
    items, total = service.list_profiles(session, limit=limit, offset=offset)
    return ProfileListResponse(
        items=[ProfileRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/profiles/{profile_id}", response_model=ProfileRead, summary="Read a saved profile")
def get_profile(profile_id: uuid.UUID, session: SessionDep, _: AdminDep) -> ProfileRead:
    return ProfileRead.model_validate(service.get_profile_or_404(session, profile_id))


@router.patch(
    "/profiles/{profile_id}",
    response_model=ProfileRead,
    summary="Correct declared information (creates an audit entry, not a new rule)",
)
def correct_profile(
    profile_id: uuid.UUID,
    payload: ProfileCorrection,
    session: SessionDep,
    principal: AdminDep,
) -> ProfileRead:
    profile = service.correct_profile(session, principal, profile_id, payload)
    return ProfileRead.model_validate(profile)


@router.delete(
    "/profiles/{profile_id}",
    response_model=ProfileRead,
    summary="Withdraw consent and soft-delete the profile",
)
def delete_profile(profile_id: uuid.UUID, session: SessionDep, principal: AdminDep) -> ProfileRead:
    profile = service.delete_profile(session, principal, profile_id)
    return ProfileRead.model_validate(profile)


@router.post(
    "/profiles/{profile_id}/saved-scholarships",
    response_model=SavedScholarshipRead,
    status_code=status.HTTP_201_CREATED,
    summary="Save a scholarship or change set to track",
)
def save_scholarship(
    profile_id: uuid.UUID,
    payload: SavedScholarshipCreate,
    session: SessionDep,
    principal: AdminDep,
) -> SavedScholarshipRead:
    saved = service.save_scholarship(session, principal, profile_id, payload)
    return SavedScholarshipRead.model_validate(saved)


@router.get(
    "/profiles/{profile_id}/saved-scholarships",
    response_model=list[SavedScholarshipRead],
    summary="List saved scholarships for a profile",
)
def list_saved_scholarships(
    profile_id: uuid.UUID, session: SessionDep, _: AdminDep
) -> list[SavedScholarshipRead]:
    return [
        SavedScholarshipRead.model_validate(item)
        for item in service.list_saved_scholarships(session, profile_id)
    ]


@router.delete(
    "/saved-scholarships/{saved_id}",
    response_model=SavedScholarshipRead,
    summary="Stop tracking a saved scholarship",
)
def delete_saved_scholarship(
    saved_id: uuid.UUID, session: SessionDep, principal: AdminDep
) -> SavedScholarshipRead:
    saved = service.delete_saved_scholarship(session, principal, saved_id)
    return SavedScholarshipRead.model_validate(saved)


@router.post(
    "/impact-assessments",
    response_model=ImpactAssessmentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Assess a profile against one verified change set",
)
def create_assessment(
    request: Request,
    payload: AssessmentRequest,
    session: SessionDep,
    principal: AdminDep,
) -> ImpactAssessmentRead:
    assessment = service.create_assessment(session, principal, payload)
    return service.build_assessment_read(session, assessment)


@router.get(
    "/impact-assessments",
    response_model=ImpactAssessmentListResponse,
    summary="List impact assessments",
)
def list_assessments(
    session: SessionDep,
    _: AdminDep,
    profile_id: uuid.UUID | None = None,
    change_set_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> ImpactAssessmentListResponse:
    items, total = service.list_assessments(
        session,
        profile_id=profile_id,
        change_set_id=change_set_id,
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
    "/impact-assessments/{assessment_id}",
    response_model=ImpactAssessmentRead,
    summary="Assessment with typed factors, evidence and unknowns",
)
def get_assessment(
    assessment_id: uuid.UUID, session: SessionDep, _: AdminDep
) -> ImpactAssessmentRead:
    assessment = service.get_assessment_or_404(session, assessment_id)
    return service.build_assessment_read(session, assessment)
