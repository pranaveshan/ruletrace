"""Legal acceptance, data export and account deletion.

All accounts and schemes are synthetic fixtures.
"""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.audit import AuditEvent
from app.models.legal import LegalAcceptance
from app.models.portal import SavedScheme
from app.modules.legal.documents import current_versions

BASE = "/api/v1"
PASSWORD = "correct-horse-battery-9"
LEGAL = {
    "terms_of_service_version": current_versions()["terms_of_service"],
    "privacy_policy_version": current_versions()["privacy_policy"],
}


def register(client: TestClient, email: str = "legal@example.com") -> dict[str, str]:
    response = client.post(
        f"{BASE}/auth/register",
        json={**LEGAL, "email": email, "password": PASSWORD, "display_name": "Legal Tester"},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def create_scheme(client: TestClient, admin_headers: dict[str, str]) -> dict[str, Any]:
    response = client.post(
        f"{BASE}/schemes",
        json={
            "scheme_key": "fixture-legal-scheme",
            "name": "[FICTIONAL TEST FIXTURE] Legal Scheme",
            "administering_body": "[FICTIONAL TEST FIXTURE] Example Department",
            "level": "central",
            "status": "active",
            "is_fictional": True,
        },
        headers=admin_headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


# --- registration acceptance ---------------------------------------------


def test_registration_requires_acceptance_of_current_documents(client: TestClient) -> None:
    missing = client.post(
        f"{BASE}/auth/register",
        json={"email": "missing@example.com", "password": PASSWORD},
    )
    assert missing.status_code == 422, missing.text

    stale = client.post(
        f"{BASE}/auth/register",
        json={
            "email": "stale@example.com",
            "password": PASSWORD,
            "terms_of_service_version": "2020-01-01",
            "privacy_policy_version": current_versions()["privacy_policy"],
        },
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["code"] == "legal_documents_changed"


def test_registration_records_accepted_versions(client: TestClient, db_session: Session) -> None:
    headers = register(client)
    status = client.get(f"{BASE}/legal/acceptance", headers=headers)
    assert status.status_code == 200, status.text
    body = status.json()
    assert body["up_to_date"] is True
    assert body["missing_documents"] == []
    accepted = {item["document"]: item for item in body["accepted"]}
    assert accepted["terms_of_service"]["document_version"] == LEGAL["terms_of_service_version"]
    assert accepted["privacy_policy"]["document_version"] == LEGAL["privacy_policy_version"]
    assert accepted["terms_of_service"]["source"] == "registration"
    assert accepted["terms_of_service"]["accepted_at"] is not None

    rows = db_session.scalar(select(func.count()).select_from(LegalAcceptance))
    assert rows == 2


def test_document_versions_are_public(client: TestClient) -> None:
    response = client.get(f"{BASE}/legal/documents")
    assert response.status_code == 200
    body = response.json()
    assert {item["document"] for item in body["documents"]} == {
        "terms_of_service",
        "privacy_policy",
    }
    assert body["terms_of_service_version"] == LEGAL["terms_of_service_version"]


def test_reacceptance_is_idempotent_and_rejects_stale_versions(
    client: TestClient, db_session: Session
) -> None:
    headers = register(client, "reaccept@example.com")

    same = client.post(f"{BASE}/legal/acceptance", json=LEGAL, headers=headers)
    assert same.status_code == 200, same.text
    assert len(same.json()["accepted"]) == 2
    rows = db_session.scalar(select(func.count()).select_from(LegalAcceptance))
    assert rows == 2

    stale = client.post(
        f"{BASE}/legal/acceptance",
        json={
            "terms_of_service_version": "2020-01-01",
            "privacy_policy_version": LEGAL["privacy_policy_version"],
        },
        headers=headers,
    )
    assert stale.status_code == 409
    assert stale.json()["code"] == "legal_documents_changed"


def test_acceptance_endpoints_require_authentication(client: TestClient) -> None:
    assert client.get(f"{BASE}/legal/acceptance").status_code == 401
    assert client.post(f"{BASE}/legal/acceptance", json=LEGAL).status_code == 401


# --- data export ----------------------------------------------------------


def test_export_requires_authentication(client: TestClient) -> None:
    assert client.get(f"{BASE}/me/export").status_code == 401


def test_export_contains_account_and_applicant_data(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    headers = register(client, "export@example.com")
    scheme = create_scheme(client, admin_headers)
    saved = client.post(f"{BASE}/portal/schemes/{scheme['id']}/save", headers=headers)
    assert saved.status_code == 201, saved.text

    response = client.get(f"{BASE}/me/export", headers=headers)
    assert response.status_code == 200, response.text
    assert "attachment" in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "no-store"

    body = response.json()
    assert body["format_version"] == "ruletrace-export-v1"
    assert body["account"]["email"] == "export@example.com"
    assert body["account"]["role"] == "reader"
    assert body["saved_schemes"][0]["scheme_key"] == "fixture-legal-scheme"
    assert body["legal_acceptances"]
    assert "browser_storage_note" in body


# --- account deletion -----------------------------------------------------


def test_deletion_requires_password_and_explicit_confirmation(client: TestClient) -> None:
    headers = register(client, "delete-check@example.com")

    wrong_password = client.post(
        f"{BASE}/me/deletion",
        json={"password": "not-the-password", "confirm": "DELETE"},
        headers=headers,
    )
    assert wrong_password.status_code == 403
    assert wrong_password.json()["code"] == "invalid_password"

    wrong_confirm = client.post(
        f"{BASE}/me/deletion",
        json={"password": PASSWORD, "confirm": "delete"},
        headers=headers,
    )
    assert wrong_confirm.status_code == 422

    assert client.get(f"{BASE}/auth/me", headers=headers).status_code == 200


def test_deletion_removes_account_data_and_retains_audit(
    client: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    headers = register(client, "delete@example.com")
    scheme = create_scheme(client, admin_headers)
    assert (
        client.post(f"{BASE}/portal/schemes/{scheme['id']}/save", headers=headers).status_code
        == 201
    )

    response = client.post(
        f"{BASE}/me/deletion",
        json={"password": PASSWORD, "confirm": "DELETE"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["deleted"] is True
    assert body["retained"] == ["audit_event"]
    assert body["removed"]["saved_schemes"] == 1
    assert body["removed"]["legal_acceptances"] == 2

    # The session is gone with the account.
    assert client.get(f"{BASE}/auth/me", headers=headers).status_code == 401
    assert (
        client.post(
            f"{BASE}/auth/login", json={"email": "delete@example.com", "password": PASSWORD}
        ).status_code
        == 401
    )

    db_session.expire_all()
    assert db_session.scalar(select(func.count()).select_from(SavedScheme)) == 0
    assert db_session.scalar(select(func.count()).select_from(LegalAcceptance)) == 0

    # Audit retention: the hash-chained log keeps a pseudonymous deletion record.
    deletion_events = list(
        db_session.scalars(select(AuditEvent).where(AuditEvent.action == "user.deleted"))
    )
    assert len(deletion_events) == 1
    assert "delete@example.com" not in (deletion_events[0].actor_ref or "")
    assert client.get(f"{BASE}/audit/verify", headers=admin_headers).json()["valid"] is True


def test_deletion_requires_authentication(client: TestClient) -> None:
    assert (
        client.post(
            f"{BASE}/me/deletion", json={"password": PASSWORD, "confirm": "DELETE"}
        ).status_code
        == 401
    )
