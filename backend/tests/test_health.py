"""Health and readiness behaviour."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.api import health as health_module


def test_liveness_is_independent_of_dependencies(client: TestClient) -> None:
    response = client.get("/healthz")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["environment"] == "test"
    assert body["version"]


def test_readiness_reports_ready_when_checks_pass(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(health_module, "ping_database", lambda settings=None: True)
    monkeypatch.setattr(health_module, "ping_redis", lambda settings=None: True)

    response = client.get("/readyz")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {"database": "ok", "redis": "ok"},
        "version": response.json()["version"],
    }


def test_readiness_returns_503_when_database_is_unavailable(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(health_module, "ping_database", lambda settings=None: False)
    monkeypatch.setattr(health_module, "ping_redis", lambda settings=None: True)

    response = client.get("/readyz")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert body["checks"]["database"] == "unavailable"
    assert body["checks"]["redis"] == "ok"


def test_request_id_is_echoed_when_valid(client: TestClient) -> None:
    response = client.get("/healthz", headers={"X-Request-Id": "test-request-123"})

    assert response.headers["X-Request-Id"] == "test-request-123"


def test_invalid_request_id_is_replaced(client: TestClient) -> None:
    response = client.get("/healthz", headers={"X-Request-Id": "bad id!"})

    returned = response.headers["X-Request-Id"]
    assert returned != "bad id!"
    uuid.UUID(returned)  # generated ids are UUID4 strings


def test_service_info_points_at_operational_endpoints(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    body = response.json()
    assert body["health_url"] == "/healthz"
    assert body["readiness_url"] == "/readyz"
    assert body["api_v1_prefix"] == "/api/v1"
    assert body["docs_url"] is None


def test_api_documentation_is_disabled_by_default(client: TestClient) -> None:
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_baseline_security_headers_are_present(client: TestClient) -> None:
    response = client.get("/healthz")

    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert "camera=()" in response.headers["Permissions-Policy"]


def test_oversized_request_body_is_rejected(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login",
        content=b"x" * 1_100_000,
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 413
    assert response.json()["code"] == "payload_too_large"
