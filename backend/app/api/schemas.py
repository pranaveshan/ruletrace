"""Response models for operational endpoints."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class LivenessResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    environment: str


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: dict[str, Literal["ok", "unavailable"]]
    version: str


class ServiceInfoResponse(BaseModel):
    name: str
    version: str
    environment: str
    docs_url: str | None
    openapi_url: str | None
    health_url: str
    readiness_url: str
    api_v1_prefix: str


class ProblemDetail(BaseModel):
    """RFC 7807 problem document (subset used by this service)."""

    type: str
    title: str
    status: int
    code: str
    detail: str | None = None
    instance: str | None = None
    request_id: str | None = None
