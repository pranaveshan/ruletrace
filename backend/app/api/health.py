"""Liveness and readiness endpoints.

``/healthz`` is a process check with no dependencies: it must stay cheap and must
never touch PostgreSQL or Redis.

``/readyz`` reports dependency reachability. It is deliberately fail-closed: any
unreachable dependency returns HTTP 503 so an orchestrator does not route traffic
to an instance that cannot serve reads.
"""

from __future__ import annotations

from fastapi import APIRouter, Request, Response, status

from app import __version__
from app.api.schemas import LivenessResponse, ReadinessResponse
from app.core.config import Settings
from app.core.db import ping_database
from app.core.redis import ping_redis

router = APIRouter(tags=["operations"])


def _settings(request: Request) -> Settings:
    return request.app.state.settings


@router.get("/healthz", response_model=LivenessResponse, summary="Liveness probe")
def liveness(request: Request) -> LivenessResponse:
    settings = _settings(request)
    return LivenessResponse(
        status="ok",
        service=settings.app_name,
        version=__version__,
        environment=settings.app_env,
    )


@router.get(
    "/readyz",
    response_model=ReadinessResponse,
    summary="Readiness probe",
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse}},
)
def readiness(request: Request, response: Response) -> ReadinessResponse:
    settings = _settings(request)
    database_ok = ping_database(settings)
    redis_ok = ping_redis(settings)

    checks = {
        "database": "ok" if database_ok else "unavailable",
        "redis": "ok" if redis_ok else "unavailable",
    }
    ready = database_ok and redis_ok
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return ReadinessResponse(
        status="ready" if ready else "not_ready",
        checks=checks,  # type: ignore[arg-type]
        version=__version__,
    )
