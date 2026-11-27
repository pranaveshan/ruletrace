"""Administrator-only rule extraction and review endpoints.

Nothing here publishes a rule. Extraction creates quarantined candidates and rules
whose verification status is ``candidate`` or ``needs_review``; only an explicit
reviewer decision can move a rule to ``verified``.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.db import get_db_session
from app.core.security import AdminPrincipal, require_admin
from app.modules.rules import service
from app.modules.rules.errors import RuleError
from app.modules.rules.schemas import (
    CandidateListResponse,
    CandidateRead,
    RuleCorrectionRequest,
    RuleExtractionRequest,
    RuleExtractionResponse,
    RuleListResponse,
    RuleRead,
    RuleRunListResponse,
    RuleVerificationRequest,
)
from app.modules.rules.vocabulary import CATEGORIES

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_db_session)]
AdminDep = Annotated[AdminPrincipal, Depends(require_admin)]


@router.post(
    "/document-versions/{version_id}/rule-extractions",
    response_model=RuleExtractionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Extract structured candidate rules from a version's page text",
)
def extract_rules(
    request: Request,
    response: Response,
    version_id: uuid.UUID,
    payload: RuleExtractionRequest,
    session: SessionDep,
    principal: AdminDep,
) -> RuleExtractionResponse:
    run, candidates, rules, created = service.extract_rules(
        session, request.app.state.settings, principal, version_id
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    return service.build_extraction_response(session, run, candidates, rules, created=created)


@router.get(
    "/document-versions/{version_id}/rule-extractions",
    response_model=RuleRunListResponse,
    summary="List extraction runs for a version (current and historical)",
)
def list_rule_runs(
    version_id: uuid.UUID,
    session: SessionDep,
    _: AdminDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> RuleRunListResponse:
    items, total = service.list_runs(session, version_id, limit=limit, offset=offset)
    return RuleRunListResponse(
        items=[service.build_rule_run_read(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/rule-extractions/{run_id}",
    response_model=RuleExtractionResponse,
    summary="Extraction run with original model output for audit",
)
def get_rule_run(
    run_id: uuid.UUID,
    session: SessionDep,
    _: AdminDep,
) -> RuleExtractionResponse:
    run = service.get_run_or_404(session, run_id)
    return service.build_extraction_response(
        session,
        run,
        service.candidates_for_run(session, run.id),
        service.rules_for_run(session, run.id),
        created=False,
    )


@router.get(
    "/rule-extractions/{run_id}/candidates",
    response_model=CandidateListResponse,
    summary="Quarantined candidates, including rejected ones",
)
def list_candidates(
    run_id: uuid.UUID,
    session: SessionDep,
    _: AdminDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> CandidateListResponse:
    items, total = service.list_candidates(session, run_id, limit=limit, offset=offset)
    return CandidateListResponse(
        items=[CandidateRead.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/rules", response_model=RuleListResponse, summary="List extracted rules")
def list_rules(
    session: SessionDep,
    _: AdminDep,
    version_id: uuid.UUID | None = None,
    document_id: uuid.UUID | None = None,
    category: Annotated[str | None, Query(max_length=40)] = None,
    verification_status: Annotated[str | None, Query(max_length=20)] = None,
    concept_key: Annotated[str | None, Query(max_length=80)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> RuleListResponse:
    if category is not None and category not in CATEGORIES:
        raise RuleError(422, "invalid_category", "Unknown rule category.")
    items, total = service.list_rules(
        session,
        version_id=version_id,
        document_id=document_id,
        category=category,
        verification_status=verification_status,
        concept_key=concept_key,
        limit=limit,
        offset=offset,
    )
    return RuleListResponse(
        items=[service.build_rule_read(session, item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/rules/{rule_id}", response_model=RuleRead, summary="Rule with evidence spans")
def get_rule(rule_id: uuid.UUID, session: SessionDep, _: AdminDep) -> RuleRead:
    return service.build_rule_read(session, service.get_rule_or_404(session, rule_id))


@router.patch(
    "/rules/{rule_id}",
    response_model=RuleRead,
    summary="Correct a rule (creates a new revision; history is retained)",
)
def correct_rule(
    rule_id: uuid.UUID,
    payload: RuleCorrectionRequest,
    session: SessionDep,
    principal: AdminDep,
) -> RuleRead:
    revision = service.correct_rule(session, principal, rule_id, payload)
    return service.build_rule_read(session, revision)


@router.post(
    "/rules/{rule_id}/verification",
    response_model=RuleRead,
    summary="Record a human verification decision",
)
def verify_rule(
    rule_id: uuid.UUID,
    payload: RuleVerificationRequest,
    session: SessionDep,
    principal: AdminDep,
) -> RuleRead:
    rule = service.decide_rule(session, principal, rule_id, payload)
    return service.build_rule_read(session, rule)
