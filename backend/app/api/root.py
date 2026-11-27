"""Service root: identifies the deployment and links to operational endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app import __version__
from app.api.schemas import ServiceInfoResponse

router = APIRouter(tags=["operations"])


@router.get("/", response_model=ServiceInfoResponse, summary="Service information")
def service_info(request: Request) -> ServiceInfoResponse:
    settings = request.app.state.settings
    return ServiceInfoResponse(
        name=settings.app_name,
        version=__version__,
        environment=settings.app_env,
        docs_url="/docs" if settings.enable_api_docs else None,
        openapi_url="/openapi.json" if settings.enable_api_docs else None,
        health_url="/healthz",
        readiness_url="/readyz",
        api_v1_prefix=settings.api_v1_prefix,
    )
