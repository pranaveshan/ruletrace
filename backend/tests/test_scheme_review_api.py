"""Scheme review decisions: approval, overturn, permissions and persistence.

Every scheme here is a synthetic, clearly fictional fixture.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.scheme import Scheme
from app.modules.legal.documents import current_versions

BASE = "/api/v1"
PASSWORD = "correct-horse-battery-9"


def scheme_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "scheme_key": "fixture-review-scholarship",
        "name": "[FICTIONAL TEST FIXTURE] Example Review Scholarship",
        "administering_body": "[FICTIONAL TEST FIXTURE] Example Department",
        "level": "central",
        "status": "active",
        "is_fictional": True,
    }
    payload.update(overrides)
    return payload


def create_scheme(client: TestClient, headers: dict[str, str], **overrides: Any) -> dict[str, Any]:
    response = client.post(f"{BASE}/schemes", json=scheme_payload(**overrides), headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def decide(
    client: TestClient,
    headers: dict[str, str],
    scheme_id: str,
    decision: str,
    reason: str = "Fictional fixture: reviewer checked the scheme record.",
    **overrides: Any,
) -> Any:
    body: dict[str, Any] = {"decision": decision, "reason": reason}
    body.update(overrides)
    return client.post(f"{BASE}/schemes/{scheme_id}/review", json=body, headers=headers)


def register_reader(client: TestClient, email: str) -> dict[str, str]:
    response = client.post(
        f"{BASE}/auth/register",
        json={
            "email": email,
            "password": PASSWORD,
            "display_name": "Example Applicant",
            "terms_of_service_version": current_versions()["terms_of_service"],
            "privacy_policy_version": current_versions()["privacy_policy"],
        },
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


# --- authorisation --------------------------------------------------------


def test_review_endpoints_require_an_administrator(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    scheme = create_scheme(client, admin_headers)

    assert decide(client, {}, scheme["id"], "approve").status_code == 401
    assert client.get(f"{BASE}/schemes/{scheme['id']}/reviews").status_code == 401

    reader_headers = register_reader(client, "reader-review@example.com")
    forbidden = decide(client, reader_headers, scheme["id"], "approve")
    assert forbidden.status_code == 403, forbidden.text
    assert (
        client.get(f"{BASE}/schemes/{scheme['id']}/reviews", headers=reader_headers).status_code
        == 403
    )

    # The rejected attempt must not have moved the scheme.
    listed = client.get(f"{BASE}/schemes", headers=admin_headers).json()
    assert listed["items"][0]["review_status"] == "pending_review"


def test_reviewer_identity_cannot_be_supplied_by_the_client(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    scheme = create_scheme(client, admin_headers)
    response = decide(
        client,
        admin_headers,
        scheme["id"],
        "approve",
        reviewed_by_ref="someone-else",
        actor_ref="someone-else",
    )
    assert response.status_code == 422, response.text

    refreshed = client.get(f"{BASE}/schemes", headers=admin_headers).json()["items"][0]
    assert refreshed["review_status"] == "pending_review"


# --- approval -------------------------------------------------------------


def test_new_schemes_start_pending_review(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    scheme = create_scheme(client, admin_headers)
    assert scheme["review_status"] == "pending_review"
    assert scheme["reviewed_by_ref"] is None
    assert scheme["reviewed_at"] is None

    queue = client.get(
        f"{BASE}/schemes", headers=admin_headers, params={"review_status": "pending_review"}
    )
    assert queue.status_code == 200, queue.text
    assert queue.json()["total"] == 1


def test_approval_is_persisted_with_reviewer_identity_and_history(
    client: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    scheme = create_scheme(client, admin_headers)
    reason = "Fictional fixture: notification text and issuing authority verified."

    response = decide(client, admin_headers, scheme["id"], "approve", reason=reason)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["decision"] == "approve"
    assert body["scheme"]["review_status"] == "approved"
    assert body["scheme"]["previous_review_status"] == "pending_review"
    assert body["scheme"]["review_note"] == reason
    assert body["scheme"]["reviewed_by_ref"]
    assert body["scheme"]["reviewed_at"] is not None
    assert isinstance(body["audit_event_id"], int)

    # A fresh request (equivalent to a page reload) reads the committed row.
    detail = client.get(f"{BASE}/schemes", headers=admin_headers, params={"limit": 200}).json()
    approved = [item for item in detail["items"] if item["id"] == scheme["id"]]
    assert approved and approved[0]["review_status"] == "approved"
    assert approved[0]["review_note"] == reason

    # Persistence is in the database, not just in the response object.
    stored = db_session.scalar(select(Scheme).where(Scheme.id == uuid.UUID(scheme["id"])))
    assert stored is not None
    assert stored.review_status == "approved"

    history = client.get(f"{BASE}/schemes/{scheme['id']}/reviews", headers=admin_headers)
    assert history.status_code == 200, history.text
    items = history.json()["items"]
    assert len(items) == 1
    assert items[0]["action"] == "scheme.approved"
    assert items[0]["changes"]["from_review_status"] == "pending_review"
    assert items[0]["changes"]["to_review_status"] == "approved"
    assert items[0]["reason"] == reason


def test_duplicate_approval_is_rejected_without_changing_state(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    scheme = create_scheme(client, admin_headers)
    assert decide(client, admin_headers, scheme["id"], "approve").status_code == 200

    duplicate = decide(client, admin_headers, scheme["id"], "approve", reason="Second attempt.")
    assert duplicate.status_code == 409, duplicate.text
    assert duplicate.json()["code"] == "already_approved"

    history = client.get(f"{BASE}/schemes/{scheme['id']}/reviews", headers=admin_headers).json()
    assert len(history["items"]) == 1
    assert history["review_status"] == "approved"


def test_stale_expected_status_is_a_conflict(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    scheme = create_scheme(client, admin_headers)
    assert decide(client, admin_headers, scheme["id"], "approve").status_code == 200

    stale = decide(
        client,
        admin_headers,
        scheme["id"],
        "overturn",
        expected_review_status="pending_review",
    )
    assert stale.status_code == 409, stale.text
    assert stale.json()["code"] == "review_conflict"

    history = client.get(f"{BASE}/schemes/{scheme['id']}/reviews", headers=admin_headers).json()
    assert history["review_status"] == "approved"


# --- overturn -------------------------------------------------------------


def test_overturn_preserves_the_previous_decision(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    scheme = create_scheme(client, admin_headers)
    assert decide(client, admin_headers, scheme["id"], "approve").status_code == 200

    reason = "Fictional fixture: the source no longer supports this scheme record."
    response = decide(client, admin_headers, scheme["id"], "overturn", reason=reason)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["scheme"]["review_status"] == "overturned"
    assert body["scheme"]["previous_review_status"] == "approved"
    assert body["scheme"]["review_note"] == reason

    history = client.get(f"{BASE}/schemes/{scheme['id']}/reviews", headers=admin_headers).json()
    assert history["review_status"] == "overturned"
    actions = [item["action"] for item in history["items"]]
    assert actions == ["scheme.overturned", "scheme.approved"]
    assert history["items"][1]["changes"]["to_review_status"] == "approved"

    reloaded = client.get(
        f"{BASE}/schemes", headers=admin_headers, params={"review_status": "overturned"}
    ).json()
    assert [item["id"] for item in reloaded["items"]] == [scheme["id"]]


def test_overturn_requires_a_prior_approval(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    scheme = create_scheme(client, admin_headers)

    response = decide(client, admin_headers, scheme["id"], "overturn")
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "invalid_review_transition"

    history = client.get(f"{BASE}/schemes/{scheme['id']}/reviews", headers=admin_headers).json()
    assert history["review_status"] == "pending_review"
    assert history["items"] == []


def test_overturn_requires_a_reason(client: TestClient, admin_headers: dict[str, str]) -> None:
    scheme = create_scheme(client, admin_headers)
    assert decide(client, admin_headers, scheme["id"], "approve").status_code == 200

    missing = client.post(
        f"{BASE}/schemes/{scheme['id']}/review",
        json={"decision": "overturn"},
        headers=admin_headers,
    )
    assert missing.status_code == 422, missing.text

    too_short = decide(client, admin_headers, scheme["id"], "overturn", reason="too short")
    assert too_short.status_code == 422, too_short.text

    history = client.get(f"{BASE}/schemes/{scheme['id']}/reviews", headers=admin_headers).json()
    assert history["review_status"] == "approved"


def test_overturned_scheme_can_be_reapproved(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    scheme = create_scheme(client, admin_headers)
    assert decide(client, admin_headers, scheme["id"], "approve").status_code == 200
    assert decide(client, admin_headers, scheme["id"], "overturn").status_code == 200

    response = decide(
        client,
        admin_headers,
        scheme["id"],
        "approve",
        reason="Fictional fixture: corrected record re-reviewed and approved.",
    )
    assert response.status_code == 200, response.text
    assert response.json()["scheme"]["review_status"] == "approved"
    assert response.json()["scheme"]["previous_review_status"] == "overturned"

    history = client.get(f"{BASE}/schemes/{scheme['id']}/reviews", headers=admin_headers).json()
    assert [item["action"] for item in history["items"]] == [
        "scheme.approved",
        "scheme.overturned",
        "scheme.approved",
    ]


# --- missing records ------------------------------------------------------


def test_unknown_scheme_is_not_found(client: TestClient, admin_headers: dict[str, str]) -> None:
    missing_id = "11111111-1111-4111-8111-111111111111"
    response = decide(client, admin_headers, missing_id, "approve")
    assert response.status_code == 404, response.text
    assert response.json()["code"] == "scheme_not_found"

    history = client.get(f"{BASE}/schemes/{missing_id}/reviews", headers=admin_headers)
    assert history.status_code == 404
