"""Authentication, session and role-boundary tests."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import RegistryError
from app.core.rate_limit import rate_limit
from app.models.user import AppUser
from app.modules.auth import service as auth_service
from app.modules.auth.schemas import LoginRequest
from app.modules.legal.documents import current_versions

BASE = "/api/v1"
PASSWORD = "correct-horse-battery-9"
LEGAL = {
    "terms_of_service_version": current_versions()["terms_of_service"],
    "privacy_policy_version": current_versions()["privacy_policy"],
}


def register(
    client: TestClient, email: str = "applicant@example.com", password: str = PASSWORD
) -> dict[str, Any]:
    response = client.post(
        f"{BASE}/auth/register",
        json={**LEGAL, "email": email, "password": password, "display_name": "Example Applicant"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_registration_login_me_and_logout(
    client: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    body = register(client, "Applicant@Example.com")
    assert body["token_type"] == "bearer"
    assert body["user"]["role"] == "reader"
    assert body["user"]["email"] == "applicant@example.com"
    token = body["access_token"]

    me = client.get(f"{BASE}/auth/me", headers=headers(token))
    assert me.status_code == 200
    assert me.json()["email"] == "applicant@example.com"

    login = client.post(
        f"{BASE}/auth/login",
        json={"email": "APPLICANT@example.com", "password": PASSWORD},
    )
    assert login.status_code == 200, login.text
    second_token = login.json()["access_token"]
    assert second_token != token

    logout = client.post(f"{BASE}/auth/logout", headers=headers(second_token))
    assert logout.status_code == 204
    assert client.get(f"{BASE}/auth/me", headers=headers(second_token)).status_code == 401

    # The first session remains valid; logout only revokes the presented session.
    assert client.get(f"{BASE}/auth/me", headers=headers(token)).status_code == 200
    assert client.get(f"{BASE}/audit/verify", headers=admin_headers).status_code == 200


def test_registration_and_login_failures(client: TestClient) -> None:
    register(client, "duplicate@example.com")

    duplicate = client.post(
        f"{BASE}/auth/register",
        json={**LEGAL, "email": "duplicate@example.com", "password": PASSWORD},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "email_already_registered"

    weak = client.post(
        f"{BASE}/auth/register",
        json={**LEGAL, "email": "weak@example.com", "password": "short"},
    )
    assert weak.status_code == 422

    wrong = client.post(
        f"{BASE}/auth/login",
        json={"email": "duplicate@example.com", "password": "not-the-password"},
    )
    assert wrong.status_code == 401
    assert wrong.json()["code"] == "invalid_credentials"

    missing = client.get(f"{BASE}/auth/me")
    assert missing.status_code == 401


def test_inactive_and_expired_sessions_are_rejected(
    client: TestClient, db_session: Session
) -> None:
    body = register(client, "inactive@example.com")
    user = db_session.scalar(select(AppUser).where(AppUser.email == "inactive@example.com"))
    assert user is not None
    user.is_active = False
    db_session.commit()

    blocked = client.post(
        f"{BASE}/auth/login",
        json={"email": "inactive@example.com", "password": PASSWORD},
    )
    assert blocked.status_code == 403
    assert blocked.json()["code"] == "account_inactive"
    assert client.get(f"{BASE}/auth/me", headers=headers(body["access_token"])).status_code == 401


def test_ordinary_users_cannot_reach_admin_surfaces(
    client: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    body = register(client)
    token_headers = headers(body["access_token"])

    # Admin-token routes reject a normal session with 403, not 401 or a listing.
    for path in (
        f"{BASE}/sources",
        f"{BASE}/documents",
        f"{BASE}/rules",
        f"{BASE}/rule-comparisons",
        f"{BASE}/admin/audit-events",
    ):
        response = client.get(path, headers=token_headers)
        assert response.status_code == 403, (path, response.text)

    user = db_session.scalar(select(AppUser).where(AppUser.email == "applicant@example.com"))
    assert user is not None
    user.role = "admin"
    db_session.commit()

    promoted = client.get(f"{BASE}/admin/audit-events", headers=token_headers)
    assert promoted.status_code == 200
    assert promoted.json()["total"] >= 1

    # The bootstrap token still works and is independent of user sessions.
    assert client.get(f"{BASE}/admin/audit-events", headers=admin_headers).status_code == 200


def test_rate_limiter_returns_429() -> None:
    settings = SimpleNamespace(rate_limit_enabled=True, tiny_limit=2)
    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(settings=settings)),
        client=SimpleNamespace(host="203.0.113.9"),
    )
    dependency = rate_limit("unit-test", "tiny_limit")
    dependency(request)
    dependency(request)
    with pytest.raises(RegistryError) as exc:
        dependency(request)
    assert exc.value.status_code == 429
    assert exc.value.code == "rate_limited"


def test_unknown_email_still_performs_password_verification(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    def fake_verify(password: str, encoded: str | None) -> bool:
        calls.append(encoded or "")
        return False

    monkeypatch.setattr(auth_service, "verify_password", fake_verify)

    with pytest.raises(RegistryError) as exc:
        auth_service.login_user(
            db_session,
            LoginRequest(email="missing@example.com", password="not-the-password"),
        )

    assert exc.value.code == "invalid_credentials"
    assert calls == [auth_service._DUMMY_PASSWORD_HASH]


def test_auth_and_portal_responses_are_not_cacheable(client: TestClient) -> None:
    registered = client.post(
        f"{BASE}/auth/register",
        json={**LEGAL, "email": "cache@example.com", "password": PASSWORD},
    )
    assert registered.status_code == 201
    assert "no-store" in registered.headers["cache-control"]

    login = client.post(
        f"{BASE}/auth/login",
        json={"email": "cache@example.com", "password": PASSWORD},
    )
    assert login.status_code == 200
    assert "no-store" in login.headers["cache-control"]

    profile = client.get(f"{BASE}/portal/profiles", headers=headers(login.json()["access_token"]))
    assert profile.status_code == 200
    assert "no-store" in profile.headers["cache-control"]
