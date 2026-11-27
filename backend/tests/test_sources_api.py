"""Official source registry behaviour.

Every payload here is synthetic and clearly marked as a fictional test fixture.
"""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

BASE = "/api/v1"


def source_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "slug": "fixture-state-scholarship-portal",
        "name": "[FICTIONAL TEST FIXTURE] Example State Scholarship Portal",
        "issuing_authority": "[FICTIONAL TEST FIXTURE] Example Department of Education",
        "jurisdiction_level": "state",
        "state_code": "XX",
        "trust_tier": "T1",
        "source_type": "scholarship_portal",
        "base_url": "https://scholarships.education.example.gov.in/notices",
        "allowed_domains": ["education.example.gov.in"],
        "discovery_mode": "listing_page",
        "listing_urls": {"urls": ["https://scholarships.education.example.gov.in/notices"]},
        "monitoring_interval_minutes": 720,
        "robots_policy_reviewed_at": "2026-11-01",
        "terms_review_notes": "Fictional fixture: robots and terms permit notification retrieval.",
        "is_fictional": True,
    }
    payload.update(overrides)
    return payload


def scheme_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "scheme_key": "fixture-example-scholarship",
        "name": "[FICTIONAL TEST FIXTURE] Example Scholarship",
        "administering_body": "[FICTIONAL TEST FIXTURE] Example Department",
        "level": "state",
        "state_code": "XX",
        "status": "active",
        "is_fictional": True,
    }
    payload.update(overrides)
    return payload


def create_source(client: TestClient, headers: dict[str, str], **overrides: Any) -> dict[str, Any]:
    response = client.post(f"{BASE}/sources", json=source_payload(**overrides), headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def approve(client: TestClient, headers: dict[str, str], source_id: str, **overrides: Any) -> Any:
    body = {"reason": "Fictional fixture: robots and terms reviewed before approval."}
    body.update(overrides)
    return client.post(f"{BASE}/sources/{source_id}/approve", json=body, headers=headers)


def create_scheme(client: TestClient, headers: dict[str, str], **overrides: Any) -> dict[str, Any]:
    response = client.post(f"{BASE}/schemes", json=scheme_payload(**overrides), headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


# --- authentication -------------------------------------------------------


def test_registry_requires_admin_token(client: TestClient) -> None:
    assert client.get(f"{BASE}/sources").status_code == 401
    assert client.post(f"{BASE}/sources", json=source_payload()).status_code == 401
    assert client.get(f"{BASE}/schemes").status_code == 401


def test_invalid_admin_token_is_rejected(client: TestClient, admin_headers: dict[str, str]) -> None:
    response = client.get(f"{BASE}/sources", headers={"Authorization": "Bearer wrong-token"})
    assert response.status_code == 401


# --- creation and validation ---------------------------------------------


def test_created_source_starts_in_review(client: TestClient, admin_headers: dict[str, str]) -> None:
    body = create_source(client, admin_headers)

    assert body["monitoring_status"] == "review_required"
    assert body["approved_at"] is None
    assert body["approved_by_ref"] is None
    assert body["last_successful_check_at"] is None
    assert body["last_observed_document_sha256"] is None
    assert body["is_fictional"] is True
    assert body["schemes"] == []


def test_duplicate_slug_is_rejected(client: TestClient, admin_headers: dict[str, str]) -> None:
    create_source(client, admin_headers)
    response = client.post(
        f"{BASE}/sources", json=source_payload(name="Another name"), headers=admin_headers
    )

    assert response.status_code == 409
    assert response.json()["code"] == "duplicate_slug"


def test_http_url_is_rejected(client: TestClient, admin_headers: dict[str, str]) -> None:
    response = client.post(
        f"{BASE}/sources",
        json=source_payload(base_url="http://scholarships.education.example.gov.in/notices"),
        headers=admin_headers,
    )

    assert response.status_code == 422
    assert response.json()["code"] == "insecure_source_url"


def test_url_host_must_be_allowlisted(client: TestClient, admin_headers: dict[str, str]) -> None:
    response = client.post(
        f"{BASE}/sources",
        json=source_payload(base_url="https://other.example.gov.in/notices"),
        headers=admin_headers,
    )

    assert response.status_code == 422
    assert response.json()["code"] == "domain_not_allowlisted"


def test_non_government_suffix_is_rejected(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    response = client.post(
        f"{BASE}/sources",
        json=source_payload(
            base_url="https://scholarships.example.com/notices",
            allowed_domains=["example.com"],
            listing_urls={},
        ),
        headers=admin_headers,
    )

    assert response.status_code == 422
    assert response.json()["code"] == "domain_suffix_not_allowed"


def test_status_cannot_be_set_at_creation(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    response = client.post(
        f"{BASE}/sources",
        json=source_payload(monitoring_status="enabled"),
        headers=admin_headers,
    )

    assert response.status_code == 422


def test_ip_and_localhost_urls_are_rejected(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    response = client.post(
        f"{BASE}/sources",
        json=source_payload(
            base_url="https://127.0.0.1/notices",
            allowed_domains=["127.0.0.1"],
        ),
        headers=admin_headers,
    )

    assert response.status_code == 422


def test_url_control_characters_and_backslashes_are_rejected(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    for unsafe in (
        "https://scholarships.education.example.gov.in\t/notices",
        "https://scholarships.education.example.gov.in\n/notices",
        "https://scholarships.education.example.gov.in\\notices",
    ):
        response = client.post(
            f"{BASE}/sources",
            json=source_payload(base_url=unsafe),
            headers=admin_headers,
        )
        assert response.status_code == 422, (unsafe, response.text)
        assert response.json()["code"] == "invalid_source_url"


# --- approval and status --------------------------------------------------


def test_enable_without_approval_is_refused(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    source = create_source(client, admin_headers)

    response = client.post(
        f"{BASE}/sources/{source['id']}/status",
        json={"status": "enabled", "reason": "Fictional fixture: attempt without approval."},
        headers=admin_headers,
    )

    assert response.status_code == 409
    assert response.json()["code"] == "approval_required"


def test_approval_requires_robots_and_terms(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    source = create_source(
        client, admin_headers, robots_policy_reviewed_at=None, terms_review_notes=None
    )

    response = approve(client, admin_headers, source["id"])

    assert response.status_code == 409
    assert response.json()["code"] == "robots_review_missing"


def test_approval_enables_monitoring(client: TestClient, admin_headers: dict[str, str]) -> None:
    source = create_source(client, admin_headers)

    response = approve(client, admin_headers, source["id"])

    assert response.status_code == 200
    body = response.json()
    assert body["monitoring_status"] == "enabled"
    assert body["approved_at"] is not None
    assert body["approved_by_ref"].startswith("admin-token:")


def test_disable_and_reenable_keeps_approval(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    source = create_source(client, admin_headers)
    approve(client, admin_headers, source["id"])

    disabled = client.post(
        f"{BASE}/sources/{source['id']}/status",
        json={"status": "disabled", "reason": "Fictional fixture: temporary pause."},
        headers=admin_headers,
    )
    assert disabled.status_code == 200
    assert disabled.json()["monitoring_status"] == "disabled"

    enabled = client.post(
        f"{BASE}/sources/{source['id']}/status",
        json={"status": "enabled", "reason": "Fictional fixture: resume monitoring."},
        headers=admin_headers,
    )
    assert enabled.status_code == 200
    assert enabled.json()["monitoring_status"] == "enabled"


def test_domain_change_resets_approval_and_review(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    source = create_source(client, admin_headers)
    approve(client, admin_headers, source["id"])

    response = client.patch(
        f"{BASE}/sources/{source['id']}",
        json={
            "base_url": "https://notices.example.ac.in/",
            "allowed_domains": ["example.ac.in"],
            "listing_urls": {},
        },
        headers=admin_headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["monitoring_status"] == "review_required"
    assert body["approved_at"] is None
    assert body["approved_by_ref"] is None
    assert body["robots_policy_reviewed_at"] is None


def test_cannot_clear_terms_while_enabled(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    source = create_source(client, admin_headers)
    approve(client, admin_headers, source["id"])

    response = client.patch(
        f"{BASE}/sources/{source['id']}",
        json={"terms_review_notes": None},
        headers=admin_headers,
    )

    assert response.status_code == 409
    assert response.json()["code"] == "review_required"

    refreshed = client.get(f"{BASE}/sources/{source['id']}", headers=admin_headers)
    assert refreshed.json()["monitoring_status"] == "enabled"
    assert refreshed.json()["terms_review_notes"] is not None


def test_empty_update_is_rejected(client: TestClient, admin_headers: dict[str, str]) -> None:
    source = create_source(client, admin_headers)

    response = client.patch(
        f"{BASE}/sources/{source['id']}", json={"name": source["name"]}, headers=admin_headers
    )

    assert response.status_code == 422
    assert response.json()["code"] == "no_change"


# --- check outcomes -------------------------------------------------------


def test_successful_check_records_time_and_hash(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    source = create_source(client, admin_headers)
    approve(client, admin_headers, source["id"])
    digest = "a" * 64

    response = client.post(
        f"{BASE}/sources/{source['id']}/check-outcomes",
        json={"outcome": "success", "document_sha256": digest},
        headers=admin_headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["last_successful_check_at"] is not None
    assert body["last_observed_document_sha256"] == digest


def test_check_outcome_rejects_invalid_hash(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    source = create_source(client, admin_headers)
    approve(client, admin_headers, source["id"])

    response = client.post(
        f"{BASE}/sources/{source['id']}/check-outcomes",
        json={"outcome": "success", "document_sha256": "not-a-hash"},
        headers=admin_headers,
    )

    assert response.status_code == 422


def test_check_outcome_requires_enabled_source(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    source = create_source(client, admin_headers)

    response = client.post(
        f"{BASE}/sources/{source['id']}/check-outcomes",
        json={"outcome": "success"},
        headers=admin_headers,
    )

    assert response.status_code == 409
    assert response.json()["code"] == "source_not_enabled"


# --- schemes --------------------------------------------------------------


def test_scheme_link_and_unlink(client: TestClient, admin_headers: dict[str, str]) -> None:
    source = create_source(client, admin_headers)
    scheme = create_scheme(client, admin_headers)

    linked = client.post(
        f"{BASE}/sources/{source['id']}/schemes",
        json={"scheme_id": scheme["id"]},
        headers=admin_headers,
    )
    assert linked.status_code == 200
    assert [item["scheme_key"] for item in linked.json()["schemes"]] == [
        "fixture-example-scholarship"
    ]

    unlinked = client.delete(
        f"{BASE}/sources/{source['id']}/schemes/{scheme['id']}", headers=admin_headers
    )
    assert unlinked.status_code == 204

    refreshed = client.get(f"{BASE}/sources/{source['id']}", headers=admin_headers)
    assert refreshed.json()["schemes"] == []


def test_filter_by_scheme_key(client: TestClient, admin_headers: dict[str, str]) -> None:
    scheme = create_scheme(client, admin_headers)
    source = create_source(
        client, admin_headers, initial_scheme_ids=[scheme["id"]], is_fictional=True
    )

    response = client.get(
        f"{BASE}/sources",
        params={"scheme_key": "fixture-example-scholarship"},
        headers=admin_headers,
    )

    assert response.status_code == 200
    assert [item["id"] for item in response.json()["items"]] == [source["id"]]


# --- audit trail ----------------------------------------------------------


def test_audit_trail_records_changes(client: TestClient, admin_headers: dict[str, str]) -> None:
    source = create_source(client, admin_headers)
    approve(client, admin_headers, source["id"])
    client.post(
        f"{BASE}/sources/{source['id']}/status",
        json={"status": "disabled", "reason": "Fictional fixture: audit trail check."},
        headers=admin_headers,
    )

    response = client.get(f"{BASE}/sources/{source['id']}/audit", headers=admin_headers)

    assert response.status_code == 200
    events = response.json()
    actions = [event["action"] for event in events]
    assert actions[0] == "source.status_changed"
    assert "source.approved" in actions
    assert actions[-1] == "source.created"
    assert all(event["actor_ref"].startswith("admin-token:") for event in events)
    assert events[0]["changes"] == {"from": "enabled", "to": "disabled"}


def test_audit_chain_verifies(client: TestClient, admin_headers: dict[str, str]) -> None:
    source = create_source(client, admin_headers)
    approve(client, admin_headers, source["id"])
    create_scheme(client, admin_headers)

    response = client.get(f"{BASE}/audit/verify", headers=admin_headers)

    assert response.status_code == 200
    body = response.json()
    assert body["valid"] is True
    assert body["checked"] >= 3
    assert body["first_invalid_id"] is None


def test_audit_is_scoped_to_source(client: TestClient, admin_headers: dict[str, str]) -> None:
    first = create_source(client, admin_headers)
    second = create_source(
        client,
        admin_headers,
        slug="fixture-second-portal",
        name="[FICTIONAL TEST FIXTURE] Second Portal",
        base_url="https://second.example.gov.in/",
        allowed_domains=["example.gov.in"],
        listing_urls={},
    )

    first_audit = client.get(f"{BASE}/sources/{first['id']}/audit", headers=admin_headers)
    second_audit = client.get(f"{BASE}/sources/{second['id']}/audit", headers=admin_headers)

    assert {event["source_id"] for event in first_audit.json()} == {first["id"]}
    assert {event["source_id"] for event in second_audit.json()} == {second["id"]}


# --- listing --------------------------------------------------------------


def test_list_filters_and_counts(client: TestClient, admin_headers: dict[str, str]) -> None:
    approved = create_source(client, admin_headers)
    approve(client, admin_headers, approved["id"])
    create_source(
        client,
        admin_headers,
        slug="fixture-pending-portal",
        name="[FICTIONAL TEST FIXTURE] Pending Portal",
        base_url="https://pending.example.gov.in/",
        allowed_domains=["example.gov.in"],
        listing_urls={},
    )

    response = client.get(f"{BASE}/sources", params={"status": "enabled"}, headers=admin_headers)

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["monitoring_status"] == "enabled"
    assert body["items"][0]["is_fictional"] is True


def test_unknown_source_returns_404(client: TestClient, admin_headers: dict[str, str]) -> None:
    response = client.get(
        f"{BASE}/sources/00000000-0000-0000-0000-000000000000", headers=admin_headers
    )

    assert response.status_code == 404
    assert response.json()["code"] == "source_not_found"
