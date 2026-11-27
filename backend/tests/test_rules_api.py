"""Integration tests for rule extraction, evidence and the review workflow."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models.extraction import DocumentPage
from app.modules.ingestion.dependencies import get_document_store
from app.modules.ingestion.storage import LocalDocumentStore
from tests.pdf_factory import make_pdf
from tests.test_ingestion_api import URL, FakeFetcher, approved_source, use_fetcher

BASE = "/api/v1"


@pytest.fixture()
def store(tmp_path: Path) -> LocalDocumentStore:
    return LocalDocumentStore(tmp_path / "documents")


@pytest.fixture()
def api(client: TestClient, store: LocalDocumentStore) -> TestClient:
    client.app.dependency_overrides[get_document_store] = lambda: store
    return client


def seed_version(
    api: TestClient, headers: dict[str, str], pages: list[str | None]
) -> tuple[dict[str, Any], str]:
    source = approved_source(api, headers)
    use_fetcher(api, FakeFetcher(content=make_pdf(pages)))
    response = api.post(
        f"{BASE}/sources/{source['id']}/documents",
        json={
            "url": URL,
            "title": "[FICTIONAL TEST FIXTURE] Rule notification",
            "doc_type": "notification",
            "is_fictional": True,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return source, response.json()["version"]["id"]


def extract(api: TestClient, headers: dict[str, str], version_id: str) -> Any:
    return api.post(
        f"{BASE}/document-versions/{version_id}/rule-extractions",
        json={},
        headers=headers,
    )


def test_extraction_stores_evidence_versions_and_raw_output(
    api: TestClient, admin_headers: dict[str, str]
) -> None:
    _, version_id = seed_version(
        api,
        admin_headers,
        [
            "The annual household income must not exceed Rs 2,50,000.",
            "Applicants must have passed Class 12.",
        ],
    )

    response = extract(api, admin_headers, version_id)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["created"] is True
    assert body["run"]["model_name"] == "ruletrace-deterministic-rules"
    assert body["run"]["model_version"] == "1.0.0"
    assert body["run"]["prompt_version"] == "rule-patterns-v1"
    assert body["run"]["config_hash"]
    assert body["run"]["stats"]["rules_created"] == 2
    assert len(body["run"]["raw_output"]["proposals"]) == 2

    rules = {rule["category"]: rule for rule in body["rules"]}
    income = rules["income_threshold"]
    education = rules["education_requirement"]
    assert income["verification_status"] == "candidate"
    assert income["extraction_confidence"] == 0.9
    assert income["logic"]["op"] == "lte"
    assert income["subject"] == "household.annual_income_inr"
    assert income["evidence"][0]["page_no"] == 1
    assert income["evidence"][0]["quote"] == (
        "The annual household income must not exceed Rs 2,50,000."
    )
    assert income["evidence"][0]["validation_state"] == "valid"
    assert education["logic"]["value"]["parsed"] == ["CLASS_12"]

    page = api.get(f"{BASE}/document-versions/{version_id}/pages/1", headers=admin_headers).json()
    evidence = income["evidence"][0]
    assert page["text"][evidence["char_start"] : evidence["char_end"]] == evidence["quote"]

    detail = api.get(
        f"{BASE}/document-versions/{version_id}/rule-extractions",
        headers=admin_headers,
    )
    assert detail.status_code == 200
    assert detail.json()["total"] == 1
    assert detail.json()["items"][0]["id"] == body["run"]["id"]

    run_detail = api.get(f"{BASE}/rule-extractions/{body['run']['id']}", headers=admin_headers)
    assert run_detail.status_code == 200
    assert len(run_detail.json()["candidates"]) == 2
    assert api.get(f"{BASE}/audit/verify", headers=admin_headers).json()["valid"] is True

    listed = api.get(
        f"{BASE}/rules",
        params={"version_id": version_id, "category": "income_threshold"},
        headers=admin_headers,
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["id"] == income["id"]


def test_ambiguous_rule_returns_needs_review_without_a_value(
    api: TestClient, admin_headers: dict[str, str]
) -> None:
    _, version_id = seed_version(
        api, admin_headers, ["The income limit may be notified separately."]
    )

    response = extract(api, admin_headers, version_id)

    assert response.status_code == 201
    rule = response.json()["rules"][0]
    assert rule["verification_status"] == "needs_review"
    assert rule["logic"]["op"] == "exists"
    assert "value" not in rule["logic"] or rule["logic"]["value"] is None
    assert rule["extraction_confidence"] == 0.3
    assert "threshold_missing" in rule["ambiguity_flags"]
    assert "discretionary_language" in rule["ambiguity_flags"]
    assert rule["evidence"][0]["quote"] == "The income limit may be notified separately."


def test_repeat_extraction_is_idempotent(api: TestClient, admin_headers: dict[str, str]) -> None:
    _, version_id = seed_version(
        api, admin_headers, ["The annual household income must not exceed Rs 2,50,000."]
    )

    first = extract(api, admin_headers, version_id)
    second = extract(api, admin_headers, version_id)

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["created"] is False
    assert second.json()["run"]["id"] == first.json()["run"]["id"]
    assert second.json()["rules"][0]["id"] == first.json()["rules"][0]["id"]
    assert api.get(f"{BASE}/rules", headers=admin_headers).json()["total"] == 1


def test_scanned_only_version_requires_ocr(api: TestClient, admin_headers: dict[str, str]) -> None:
    _, version_id = seed_version(api, admin_headers, [None])

    response = extract(api, admin_headers, version_id)

    assert response.status_code == 409
    assert response.json()["code"] == "ocr_required"


def test_reviewer_correction_creates_a_revision(
    api: TestClient, admin_headers: dict[str, str]
) -> None:
    _, version_id = seed_version(
        api, admin_headers, ["The annual household income must not exceed Rs 2,50,000."]
    )
    original = extract(api, admin_headers, version_id).json()["rules"][0]
    corrected_logic = {
        "fact": "household.annual_income_inr",
        "op": "lt",
        "value": {
            "type": "amount_inr",
            "parsed": 250000,
            "raw": "Rs 2,50,000",
            "unit": "INR",
        },
        "modality": "mandatory",
        "source_kind": "text",
    }

    response = api.patch(
        f"{BASE}/rules/{original['id']}",
        json={"logic": corrected_logic, "note": "Reviewer corrected the comparison operator."},
        headers=admin_headers,
    )

    assert response.status_code == 200, response.text
    revision = response.json()
    assert revision["id"] != original["id"]
    assert revision["revision_no"] == 2
    assert revision["supersedes_rule_id"] == original["id"]
    assert revision["verification_status"] == "under_review"
    assert revision["extraction_method"] == "reviewer_authored"
    assert revision["extraction_confidence"] == original["extraction_confidence"]
    assert revision["logic"]["op"] == "lt"
    assert revision["evidence"][0]["quote"] == original["evidence"][0]["quote"]

    old = api.get(f"{BASE}/rules/{original['id']}", headers=admin_headers).json()
    assert old["verification_status"] == "superseded"
    again = api.patch(
        f"{BASE}/rules/{original['id']}",
        json={"logic": corrected_logic, "note": "Attempt to revise a superseded rule."},
        headers=admin_headers,
    )
    assert again.status_code == 409
    assert api.get(f"{BASE}/audit/verify", headers=admin_headers).json()["valid"] is True


def test_correction_rejects_a_fabricated_value(
    api: TestClient, admin_headers: dict[str, str]
) -> None:
    _, version_id = seed_version(
        api, admin_headers, ["The annual household income must not exceed Rs 2,50,000."]
    )
    original = extract(api, admin_headers, version_id).json()["rules"][0]

    response = api.patch(
        f"{BASE}/rules/{original['id']}",
        json={
            "logic": {
                "fact": "household.annual_income_inr",
                "op": "lte",
                "value": {
                    "type": "amount_inr",
                    "parsed": 999999,
                    "raw": "Rs 2,50,000",
                    "unit": "INR",
                },
                "modality": "mandatory",
                "source_kind": "text",
            },
            "note": "Attempt to change a number without changing the evidence.",
        },
        headers=admin_headers,
    )

    assert response.status_code == 422
    assert response.json()["code"] == "invalid_rule_schema"
    assert "not supported by the raw evidence" in response.json()["detail"]


def test_correction_requires_a_semantic_change(
    api: TestClient, admin_headers: dict[str, str]
) -> None:
    _, version_id = seed_version(
        api, admin_headers, ["The annual household income must not exceed Rs 2,50,000."]
    )
    original = extract(api, admin_headers, version_id).json()["rules"][0]

    response = api.patch(
        f"{BASE}/rules/{original['id']}",
        json={"note": "Only a note, no rule content changed."},
        headers=admin_headers,
    )

    assert response.status_code == 422
    assert response.json()["code"] == "no_change"


def test_verification_is_separate_and_requires_valid_evidence(
    api: TestClient, admin_headers: dict[str, str], db_session
) -> None:
    _, version_id = seed_version(
        api,
        admin_headers,
        [
            "The annual household income must not exceed Rs 2,50,000.",
            "The last date for submission is 31 March 2027.",
        ],
    )
    rules = extract(api, admin_headers, version_id).json()["rules"]
    by_category = {item["category"]: item for item in rules}
    rule = by_category["income_threshold"]
    stale_rule = by_category["application_deadline"]
    assert rule["verification_status"] == "candidate"
    assert rule["verified_at"] is None

    verified = api.post(
        f"{BASE}/rules/{rule['id']}/verification",
        json={"decision": "verified", "reason": "Evidence checked against page text."},
        headers=admin_headers,
    )

    assert verified.status_code == 200, verified.text
    assert verified.json()["verification_status"] == "verified"
    assert verified.json()["verified_at"] is not None
    assert verified.json()["extraction_confidence"] == rule["extraction_confidence"]
    again = api.post(
        f"{BASE}/rules/{rule['id']}/verification",
        json={"decision": "verified", "reason": "Evidence checked again."},
        headers=admin_headers,
    )
    assert again.status_code == 409

    page = db_session.scalars(
        select(DocumentPage).where(
            DocumentPage.version_id == uuid.UUID(version_id), DocumentPage.page_no == 2
        )
    ).one()
    page.text = "Tampered page text."
    db_session.commit()

    stale = api.post(
        f"{BASE}/rules/{stale_rule['id']}/verification",
        json={"decision": "verified", "reason": "Attempt verification after tampering."},
        headers=admin_headers,
    )
    assert stale.status_code == 422
    assert stale.json()["code"] == "evidence_invalid"
    refreshed = api.get(f"{BASE}/rules/{stale_rule['id']}", headers=admin_headers).json()
    assert refreshed["evidence"][0]["validation_state"] == "failed"


def test_rule_endpoints_require_administrator(
    api: TestClient, admin_headers: dict[str, str]
) -> None:
    _, version_id = seed_version(api, admin_headers, ["No rule here."])

    assert api.get(f"{BASE}/rules").status_code == 401
    assert extract(api, {}, version_id).status_code == 401
