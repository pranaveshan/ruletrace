"""FastAPI application factory and process entry point."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.api import health, root
from app.api.v1.router import router as v1_router
from app.core.config import Settings, get_settings
from app.core.db import dispose_engine
from app.core.errors import RegistryError
from app.core.logging import configure_logging, request_id_ctx
from app.core.middleware import RequestContextMiddleware
from app.core.redis import close_redis

logger = logging.getLogger(__name__)

_STATUS_CODES = {
    400: "invalid_request",
    401: "unauthenticated",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    422: "validation_failed",
    429: "rate_limited",
    503: "temporarily_unavailable",
}


def _problem(
    *,
    status_code: int,
    title: str,
    detail: str | None = None,
    code: str | None = None,
    instance: str | None = None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "type": f"https://ruletrace.example/problems/{code or 'error'}",
        "title": title,
        "status": status_code,
        "code": code or _STATUS_CODES.get(status_code, "error"),
    }
    if detail is not None:
        body["detail"] = detail
    if instance is not None:
        body["instance"] = instance
    request_id = request_id_ctx.get()
    if request_id:
        body["request_id"] = request_id
    return body


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    logger.info(
        "application starting",
        extra={"environment": settings.app_env, "version": __version__},
    )
    try:
        yield
    finally:
        dispose_engine()
        close_redis()
        logger.info("application stopped")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the application. Explicit settings make the factory testable."""
    settings = settings or get_settings()
    configure_logging(settings)

    app = FastAPI(
        title=settings.app_name,
        description=(
            "RuleTrace backend. Two access planes: applicant endpoints under "
            "`/api/v1/auth`, `/api/v1/portal` and `/api/v1/notifications` use a bearer "
            "session; registry, ingestion, extraction, comparison and audit endpoints "
            "require an administrator token or an `admin` user. No eligibility "
            "determinations are performed or exposed by this service."
        ),
        version=__version__,
        openapi_tags=[
            {
                "name": "authentication",
                "description": (
                    "Registration, login, logout and the current user. Passwords are "
                    "PBKDF2-HMAC-SHA256 hashes; sessions are opaque bearer tokens stored "
                    "only as SHA-256 hashes and expire after seven days."
                ),
            },
            {
                "name": "schemes",
                "description": "Applicant scheme directory, search and saved schemes.",
            },
            {
                "name": "catalog",
                "description": (
                    "Read-only approved sources, documents, versions, verified rules, "
                    "evidence spans and verified rule changes."
                ),
            },
            {
                "name": "impact",
                "description": (
                    "Applicant-owned profiles and differential impact assessments. "
                    "Profiles and assessments are scoped to the authenticated account."
                ),
            },
            {
                "name": "notifications",
                "description": "The current user's notifications about reviewed change sets.",
            },
            {
                "name": "admin",
                "description": (
                    "Administrator-only audit log. Ordinary applicant sessions receive "
                    "403; the bootstrap token and users with the `admin` role are accepted."
                ),
            },
            {"name": "source-registry", "description": "Administrator source registry."},
            {"name": "ingestion", "description": "Administrator document ingestion."},
            {"name": "rule-extraction", "description": "Administrator rule extraction review."},
            {"name": "rule-comparison", "description": "Administrator version comparison."},
            {"name": "impact-assessment", "description": "Administrator impact tooling."},
        ],
        lifespan=lifespan,
        docs_url="/docs" if settings.enable_api_docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.enable_api_docs else None,
    )
    app.state.settings = settings

    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "Idempotency-Key", "X-Request-Id"],
        expose_headers=["X-Request-Id"],
    )

    app.include_router(root.router)
    app.include_router(health.router)
    app.include_router(v1_router, prefix=settings.api_v1_prefix)

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, str) else None
        return JSONResponse(
            status_code=exc.status_code,
            media_type="application/problem+json",
            content=_problem(
                status_code=exc.status_code,
                title=str(exc.detail) if detail is None else "Request failed",
                detail=detail,
                instance=request.url.path,
            ),
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RegistryError)
    async def registry_error_handler(request: Request, exc: RegistryError) -> JSONResponse:
        content = _problem(
            status_code=exc.status_code,
            title=exc.code.replace("_", " ").capitalize(),
            detail=exc.detail,
            code=exc.code,
            instance=request.url.path,
        )
        attempt_id = getattr(exc, "attempt_id", None)
        if attempt_id is not None:
            content["attempt_id"] = str(attempt_id)
        return JSONResponse(
            status_code=exc.status_code,
            media_type="application/problem+json",
            content=content,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = [
            {
                "field": ".".join(str(part) for part in error.get("loc", ())),
                "code": error.get("type", "invalid"),
                "message": error.get("msg", "Invalid value"),
            }
            for error in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            media_type="application/problem+json",
            content={
                **_problem(
                    status_code=422,
                    title="Request validation failed",
                    detail="One or more fields are invalid.",
                    code="validation_failed",
                    instance=request.url.path,
                ),
                "errors": errors,
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "unhandled exception",
            extra={"http_path": request.url.path, "http_method": request.method},
        )
        return JSONResponse(
            status_code=500,
            media_type="application/problem+json",
            content=_problem(
                status_code=500,
                title="Internal server error",
                code="internal_error",
                instance=request.url.path,
            ),
        )

    return app


app = create_app()
