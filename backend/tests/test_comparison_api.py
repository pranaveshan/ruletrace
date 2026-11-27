"""Integration tests for the rule-version comparison engine.

Synthetic document versions are created through the real ingestion API; rules are
then seeded with explicit evidence so each comparison dimension is deterministic.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.document import DocumentVersion
from app.models.extraction import DocumentPage
from app.models.rule import Rule, RuleEvidence, RuleExtractionRun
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


def seed_versions(
    api: TestClient, headers: dict[str, str], old_text: str, new_text: str
) -> tuple[str, str, str]:
    source = approved_source(api, headers)

    use_fetcher(api, FakeFetcher(content=make_pdf([old_text])))
    first = api.post(
        f"{BASE}/sources/{source['id']}/documents",
        json={
            "url": URL,
            "title": "[FICTIONAL TEST FIXTURE] Comparison notification",
            "doc_type": "notification",
            "is_fictional": True,
        },
        headers=headers,
    )
    assert first.status_code == 201, first.text

    use_fetcher(api, FakeFetcher(content=make_pdf([new_text])))
    second = api.post(
        f"{BASE}/sources/{source['id']}/documents",
        json={
            "url": URL,
            "title": "[FICTIONAL TEST FIXTURE] Comparison notification",
            "doc_type": "notification",
            "is_fictional": True,
        },
        headers=headers,
    )
    assert second.status_code == 201, second.text
    assert second.json()["version"]["version_no"] == 2
    return (
        first.json()["version"]["id"],
        second.json()["version"]["id"],
        first.json()["document"]["id"],
    )


def seed_rule(
    session: Session,
    version_id: str,
    *,
    quote: str,
    category: str,
    concept_key: str,
    fact: str,
    op: str,
    value: dict[str, Any] | None = None,
    range_: dict[str, Any] | None = None,
    modality: str = "mandatory",
    temporal: dict[str, Any] | None = None,
    verification_status: str = "verified",
    confidence: float = 0.9,
) -> Rule:
    version = session.get(DocumentVersion, uuid.UUID(version_id))
    assert version is not None
    page = session.scalars(
        select(DocumentPage).where(DocumentPage.version_id == version.id, DocumentPage.page_no == 1)
    ).one()
    start = page.text.find(quote)
    assert start >= 0, f"quote not found in page text: {quote!r}"

    run = session.scalar(
        select(RuleExtractionRun).where(RuleExtractionRun.version_id == version.id)
    )
    if run is None:
        assert version.latest_extraction_run_id is not None
        run = RuleExtractionRun(
            version_id=version.id,
            page_run_id=version.latest_extraction_run_id,
            pipeline_version="test-rules-v1",
            model_name="fixture-rules",
            model_version="1",
            prompt_version="fixture-v1",
            config_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            status="succeeded",
            stats={},
            raw_output={},
            started_at=datetime.now(UTC),
            finished_at=datetime.now(UTC),
        )
        session.add(run)
        session.flush()

    logic: dict[str, Any] = {
        "fact": fact,
        "op": op,
        "modality": modality,
        "source_kind": "text",
    }
    if value is not None:
        logic["value"] = value
    if range_ is not None:
        logic["range"] = range_

    fingerprint = hashlib.sha256(uuid.uuid4().bytes).hexdigest()
    rule = Rule(
        version_id=version.id,
        document_id=version.document_id,
        extraction_run_id=run.id,
        candidate_fingerprint=fingerprint,
        scheme_key=None,
        category=category,
        concept_key=concept_key,
        rule_schema_version="ruletrace.rule.v1",
        subject=fact,
        logic=logic,
        scope={},
        modality=modality,
        temporal=temporal or {},
        exceptions=[],
        ambiguity_flags=[],
        evidence_quality="text",
        extraction_confidence=Decimal(str(confidence)),
        extraction_method="deterministic",
        verification_status=verification_status,
        revision_no=1,
        rule_fingerprint=fingerprint,
        verified_at=datetime.now(UTC) if verification_status == "verified" else None,
        is_fictional=True,
    )
    session.add(rule)
    session.flush()
    session.add(
        RuleEvidence(
            rule_id=rule.id,
            page_run_id=version.latest_extraction_run_id,
            version_id=version.id,
            page_no=1,
            char_start=start,
            char_end=start + len(quote),
            quote=quote,
            quote_sha256=hashlib.sha256(quote.encode()).hexdigest(),
            evidence_quality="text",
            validated_at=datetime.now(UTC),
            validation_state="valid",
        )
    )
    session.commit()
    return rule


def amount(value: int, raw: str) -> dict[str, Any]:
    return {"type": "amount_inr", "parsed": value, "raw": raw, "unit": "INR"}


def compare(api: TestClient, headers: dict[str, str], old_version: str, new_version: str) -> Any:
    return api.post(
        f"{BASE}/rule-comparisons",
        json={"from_version_id": old_version, "to_version_id": new_version},
        headers=headers,
    )


def test_detects_threshold_deadline_document_benefit_and_effective_date_changes(
    api: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    old_text = (
        "Annual household income must not exceed Rs 2,50,000. "
        "The last date for submission is 31 March 2027. "
        "Applicants must submit an income certificate. "
        "The scholarship amount is Rs 25,000 per annum."
    )
    new_text = (
        "Annual household income must not exceed Rs 2,00,000. "
        "The last date for submission is 15 March 2027. "
        "Applicants must submit an income certificate and a caste certificate. "
        "The scholarship amount is Rs 30,000 per annum."
    )
    old_version, new_version, document_id = seed_versions(api, admin_headers, old_text, new_text)

    seed_rule(
        db_session,
        old_version,
        quote="Annual household income must not exceed Rs 2,50,000.",
        category="income_threshold",
        concept_key="income_ceiling",
        fact="household.annual_income_inr",
        op="lte",
        value=amount(250000, "Rs 2,50,000"),
        temporal={"effective_from": "2025-04-01"},
    )
    seed_rule(
        db_session,
        new_version,
        quote="Annual household income must not exceed Rs 2,00,000.",
        category="income_threshold",
        concept_key="income_ceiling",
        fact="household.annual_income_inr",
        op="lte",
        value=amount(200000, "Rs 2,00,000"),
        temporal={"effective_from": "2026-04-01"},
    )
    seed_rule(
        db_session,
        old_version,
        quote="The last date for submission is 31 March 2027.",
        category="application_deadline",
        concept_key="application_deadline",
        fact="application.deadline",
        op="eq",
        value={"type": "date", "parsed": "2027-03-31", "raw": "31 March 2027", "unit": None},
    )
    seed_rule(
        db_session,
        new_version,
        quote="The last date for submission is 15 March 2027.",
        category="application_deadline",
        concept_key="application_deadline",
        fact="application.deadline",
        op="eq",
        value={"type": "date", "parsed": "2027-03-15", "raw": "15 March 2027", "unit": None},
    )
    seed_rule(
        db_session,
        old_version,
        quote="Applicants must submit an income certificate.",
        category="required_documents",
        concept_key="required_document",
        fact="document.required",
        op="matches_text",
        value={
            "type": "free_text",
            "parsed": "Applicants must submit an income certificate.",
            "raw": "Applicants must submit an income certificate.",
            "unit": None,
        },
    )
    seed_rule(
        db_session,
        new_version,
        quote="Applicants must submit an income certificate and a caste certificate.",
        category="required_documents",
        concept_key="required_document",
        fact="document.required",
        op="matches_text",
        value={
            "type": "free_text",
            "parsed": "Applicants must submit an income certificate and a caste certificate.",
            "raw": "Applicants must submit an income certificate and a caste certificate.",
            "unit": None,
        },
    )
    seed_rule(
        db_session,
        old_version,
        quote="The scholarship amount is Rs 25,000 per annum.",
        category="benefit_amount",
        concept_key="benefit_amount",
        fact="benefit.amount_inr",
        op="eq",
        value=amount(25000, "Rs 25,000"),
    )
    seed_rule(
        db_session,
        new_version,
        quote="The scholarship amount is Rs 30,000 per annum.",
        category="benefit_amount",
        concept_key="benefit_amount",
        fact="benefit.amount_inr",
        op="eq",
        value=amount(30000, "Rs 30,000"),
    )

    response = compare(api, admin_headers, old_version, new_version)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["document_id"] == document_id
    assert body["has_substantive_change"] is True
    assert body["alignment_method"] == "structured_key"
    assert body["status"] == "draft"
    by_type = {item["change_type"]: item for item in body["changes"]}
    assert {
        "threshold_changed",
        "deadline_changed",
        "document_requirement_changed",
        "benefit_amount_changed",
        "effective_date_changed",
    }.issubset(by_type)

    threshold = by_type["threshold_changed"]
    assert threshold["old_value"]["value"]["parsed"] == 250000
    assert threshold["new_value"]["value"]["parsed"] == 200000
    assert threshold["old_evidence"][0]["quote"] == (
        "Annual household income must not exceed Rs 2,50,000."
    )
    assert threshold["new_evidence"][0]["quote"] == (
        "Annual household income must not exceed Rs 2,00,000."
    )
    assert threshold["effective_date"] == "2026-04-01"
    assert threshold["effective_date_status"] == "explicit"
    assert threshold["direction"] == "tightened"
    assert threshold["verification_status"] == "pending"
    assert threshold["confidence"] == 0.9

    deadline = by_type["deadline_changed"]
    assert deadline["old_value"]["value"]["parsed"] == "2027-03-31"
    assert deadline["new_value"]["value"]["parsed"] == "2027-03-15"
    assert deadline["direction"] == "tightened"

    document = by_type["document_requirement_changed"]
    assert "income certificate" in document["old_value"]["value"]["parsed"]
    assert "caste certificate" in document["new_value"]["value"]["parsed"]

    benefit = by_type["benefit_amount_changed"]
    assert benefit["old_value"]["value"]["parsed"] == 25000
    assert benefit["new_value"]["value"]["parsed"] == 30000

    effective = by_type["effective_date_changed"]
    assert effective["old_value"]["effective_from"] == "2025-04-01"
    assert effective["new_value"]["effective_from"] == "2026-04-01"
    assert effective["effective_date"] == "2026-04-01"

    detail = api.get(f"{BASE}/rule-comparisons/{body['id']}", headers=admin_headers)
    assert detail.status_code == 200
    assert len(detail.json()["changes"]) == len(body["changes"])
    assert api.get(f"{BASE}/audit/verify", headers=admin_headers).json()["valid"] is True


def test_detects_education_course_and_operator_changes(
    api: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    old_text = (
        "Applicants must have passed Class 12. "
        "Eligible courses: EXAMPLE-COURSE-A. "
        "Annual income must be below Rs 2,50,000."
    )
    new_text = (
        "Applicants must have passed Class 10. "
        "Eligible courses: EXAMPLE-COURSE-B. "
        "Annual income must be below Rs 2,50,000."
    )
    old_version, new_version, _document_id = seed_versions(api, admin_headers, old_text, new_text)

    seed_rule(
        db_session,
        old_version,
        quote="Applicants must have passed Class 12.",
        category="education_requirement",
        concept_key="education_level",
        fact="applicant.education_level",
        op="in",
        value={"type": "enum_set", "parsed": ["CLASS_12"], "raw": "Class 12", "unit": None},
    )
    seed_rule(
        db_session,
        new_version,
        quote="Applicants must have passed Class 10.",
        category="education_requirement",
        concept_key="education_level",
        fact="applicant.education_level",
        op="in",
        value={"type": "enum_set", "parsed": ["CLASS_10"], "raw": "Class 10", "unit": None},
    )
    seed_rule(
        db_session,
        old_version,
        quote="Eligible courses: EXAMPLE-COURSE-A.",
        category="eligible_courses",
        concept_key="eligible_course",
        fact="course.name",
        op="matches_text",
        value={
            "type": "free_text",
            "parsed": "EXAMPLE-COURSE-A",
            "raw": "EXAMPLE-COURSE-A",
            "unit": None,
        },
    )
    seed_rule(
        db_session,
        new_version,
        quote="Eligible courses: EXAMPLE-COURSE-B.",
        category="eligible_courses",
        concept_key="eligible_course",
        fact="course.name",
        op="matches_text",
        value={
            "type": "free_text",
            "parsed": "EXAMPLE-COURSE-B",
            "raw": "EXAMPLE-COURSE-B",
            "unit": None,
        },
    )
    seed_rule(
        db_session,
        old_version,
        quote="Annual income must be below Rs 2,50,000.",
        category="income_threshold",
        concept_key="income_ceiling",
        fact="household.annual_income_inr",
        op="lte",
        value=amount(250000, "Rs 2,50,000"),
    )
    seed_rule(
        db_session,
        new_version,
        quote="Annual income must be below Rs 2,50,000.",
        category="income_threshold",
        concept_key="income_ceiling",
        fact="household.annual_income_inr",
        op="lt",
        value=amount(250000, "Rs 2,50,000"),
    )

    body = compare(api, admin_headers, old_version, new_version).json()
    by_type = {item["change_type"]: item for item in body["changes"]}

    education = by_type["education_condition_changed"]
    assert education["old_value"]["value"]["parsed"] == ["CLASS_12"]
    assert education["new_value"]["value"]["parsed"] == ["CLASS_10"]
    assert education["old_evidence"][0]["quote"] == "Applicants must have passed Class 12."

    course = by_type["course_changed"]
    assert course["old_value"]["value"]["parsed"] == "EXAMPLE-COURSE-A"
    assert course["new_value"]["value"]["parsed"] == "EXAMPLE-COURSE-B"

    operator = by_type["operator_changed"]
    assert operator["old_value"]["op"] == "lte"
    assert operator["new_value"]["op"] == "lt"
    assert operator["verification_status"] == "needs_review"


def test_wording_only_change_is_editorial_not_substantive(
    api: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    old_text = "Annual income must not exceed Rs 2,50,000. Old edition."
    new_text = "Annual income must not exceed Rs 250000. New edition."
    old_version, new_version, _ = seed_versions(api, admin_headers, old_text, new_text)

    seed_rule(
        db_session,
        old_version,
        quote="Annual income must not exceed Rs 2,50,000.",
        category="income_threshold",
        concept_key="income_ceiling",
        fact="household.annual_income_inr",
        op="lte",
        value=amount(250000, "Rs 2,50,000"),
    )
    seed_rule(
        db_session,
        new_version,
        quote="Annual income must not exceed Rs 250000.",
        category="income_threshold",
        concept_key="income_ceiling",
        fact="household.annual_income_inr",
        op="lte",
        value=amount(250000, "Rs 250000"),
    )

    body = compare(api, admin_headers, old_version, new_version).json()

    assert len(body["changes"]) == 1
    change = body["changes"][0]
    assert change["change_type"] == "editorial_change"
    assert change["substantive"] is False
    assert body["has_substantive_change"] is False
    assert change["old_value"]["raw"] == "Rs 2,50,000"
    assert change["new_value"]["raw"] == "Rs 250000"
    assert change["old_evidence"][0]["quote"].endswith("Rs 2,50,000.")
    assert change["new_evidence"][0]["quote"].endswith("Rs 250000.")


def test_effective_date_change_without_value_change(
    api: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    old_text = "Annual income must not exceed Rs 2,50,000. Version one note."
    new_text = "Annual income must not exceed Rs 2,50,000. Version two note."
    old_version, new_version, _ = seed_versions(api, admin_headers, old_text, new_text)

    for version_id, effective in ((old_version, "2025-04-01"), (new_version, "2026-04-01")):
        seed_rule(
            db_session,
            version_id,
            quote="Annual income must not exceed Rs 2,50,000.",
            category="income_threshold",
            concept_key="income_ceiling",
            fact="household.annual_income_inr",
            op="lte",
            value=amount(250000, "Rs 2,50,000"),
            temporal={"effective_from": effective},
        )

    body = compare(api, admin_headers, old_version, new_version).json()

    assert [item["change_type"] for item in body["changes"]] == ["effective_date_changed"]
    change = body["changes"][0]
    assert change["old_value"]["effective_from"] == "2025-04-01"
    assert change["new_value"]["effective_from"] == "2026-04-01"
    assert change["effective_date"] == "2026-04-01"
    assert change["effective_date_status"] == "explicit"


def test_added_and_removed_rules_need_confirmation(
    api: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    old_text = (
        "Annual income must not exceed Rs 2,50,000. Applicants must submit an income certificate."
    )
    new_text = "Annual income must not exceed Rs 2,50,000. Renewal requires attendance."
    old_version, new_version, _ = seed_versions(api, admin_headers, old_text, new_text)

    seed_rule(
        db_session,
        old_version,
        quote="Annual income must not exceed Rs 2,50,000.",
        category="income_threshold",
        concept_key="income_ceiling",
        fact="household.annual_income_inr",
        op="lte",
        value=amount(250000, "Rs 2,50,000"),
    )
    seed_rule(
        db_session,
        new_version,
        quote="Annual income must not exceed Rs 2,50,000.",
        category="income_threshold",
        concept_key="income_ceiling",
        fact="household.annual_income_inr",
        op="lte",
        value=amount(250000, "Rs 2,50,000"),
    )
    seed_rule(
        db_session,
        old_version,
        quote="Applicants must submit an income certificate.",
        category="required_documents",
        concept_key="required_document",
        fact="document.required",
        op="matches_text",
        value={
            "type": "free_text",
            "parsed": "Applicants must submit an income certificate.",
            "raw": "Applicants must submit an income certificate.",
            "unit": None,
        },
    )
    seed_rule(
        db_session,
        new_version,
        quote="Renewal requires attendance.",
        category="renewal_condition",
        concept_key="renewal_condition",
        fact="renewal.condition",
        op="matches_text",
        value={
            "type": "free_text",
            "parsed": "Renewal requires attendance.",
            "raw": "Renewal requires attendance.",
            "unit": None,
        },
    )

    body = compare(api, admin_headers, old_version, new_version).json()

    changes = {item["change_type"]: item for item in body["changes"]}
    assert "document_requirement_removed" in changes
    assert "requirement_added" in changes
    removed = changes["document_requirement_removed"]
    added = changes["requirement_added"]
    assert removed["new_value"] is None
    assert removed["old_value"]["category"] == "required_documents"
    assert "missing_not_removal" in removed["ambiguity_flags"]
    assert removed["verification_status"] == "needs_review"
    assert removed["direction"] == "unknown"
    assert removed["old_evidence"][0]["quote"] == "Applicants must submit an income certificate."
    assert removed["new_evidence"] == []
    assert added["old_value"] is None
    assert "presence_not_confirmed" in added["ambiguity_flags"]
    assert added["verification_status"] == "needs_review"
    assert body["status"] == "blocked"
    assert body["requires_review"] is True


def test_similarity_alignment_is_flagged_and_values_remain_structured(
    api: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    old_text = "Annual household income must not exceed Rs 2,50,000. Old note."
    new_text = "The household income cannot be above Rs 2,00,000. New note."
    old_version, new_version, _ = seed_versions(api, admin_headers, old_text, new_text)

    seed_rule(
        db_session,
        old_version,
        quote="Annual household income must not exceed Rs 2,50,000.",
        category="income_threshold",
        concept_key="income_ceiling",
        fact="household.annual_income_inr",
        op="lte",
        value=amount(250000, "Rs 2,50,000"),
    )
    seed_rule(
        db_session,
        new_version,
        quote="The household income cannot be above Rs 2,00,000.",
        category="income_threshold",
        concept_key="household_income_ceiling",
        fact="household.annual_income_inr",
        op="lte",
        value=amount(200000, "Rs 2,00,000"),
    )

    body = compare(api, admin_headers, old_version, new_version).json()

    assert body["alignment_method"] in {"similarity", "mixed"}
    assert len(body["changes"]) == 1
    change = body["changes"][0]
    assert change["change_type"] == "threshold_changed"
    assert "alignment_unconfirmed" in change["ambiguity_flags"]
    assert change["verification_status"] == "needs_review"
    assert change["old_value"]["value"]["parsed"] == 250000
    assert change["new_value"]["value"]["parsed"] == 200000
    assert change["confidence"] < 1.0
    assert body["status"] == "blocked"


def test_unverified_rules_block_the_comparison(
    api: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    old_text = "Annual income must not exceed Rs 2,50,000. Old note."
    new_text = "Annual income must not exceed Rs 2,00,000. New note."
    old_version, new_version, _ = seed_versions(api, admin_headers, old_text, new_text)
    seed_rule(
        db_session,
        old_version,
        quote="Annual income must not exceed Rs 2,50,000.",
        category="income_threshold",
        concept_key="income_ceiling",
        fact="household.annual_income_inr",
        op="lte",
        value=amount(250000, "Rs 2,50,000"),
    )
    seed_rule(
        db_session,
        new_version,
        quote="Annual income must not exceed Rs 2,00,000.",
        category="income_threshold",
        concept_key="income_ceiling",
        fact="household.annual_income_inr",
        op="lte",
        value=amount(200000, "Rs 2,00,000"),
        verification_status="needs_review",
    )

    body = compare(api, admin_headers, old_version, new_version).json()

    change = body["changes"][0]
    assert change["verification_status"] == "needs_review"
    assert "extraction_unverified" in change["ambiguity_flags"]
    assert body["status"] == "blocked"
    assert "not verified" in body["blocked_reason"]


def test_change_cannot_be_confirmed_before_its_rules_are_verified(
    api: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    old_text = "Annual income must not exceed Rs 2,50,000. Old note."
    new_text = "Annual income must not exceed Rs 2,00,000. New note."
    old_version, new_version, _ = seed_versions(api, admin_headers, old_text, new_text)
    seed_rule(
        db_session,
        old_version,
        quote="Annual income must not exceed Rs 2,50,000.",
        category="income_threshold",
        concept_key="income_ceiling",
        fact="household.annual_income_inr",
        op="lte",
        value=amount(250000, "Rs 2,50,000"),
    )
    new_rule = seed_rule(
        db_session,
        new_version,
        quote="Annual income must not exceed Rs 2,00,000.",
        category="income_threshold",
        concept_key="income_ceiling",
        fact="household.annual_income_inr",
        op="lte",
        value=amount(200000, "Rs 2,00,000"),
        verification_status="needs_review",
    )
    change = compare(api, admin_headers, old_version, new_version).json()["changes"][0]

    blocked = api.patch(
        f"{BASE}/rule-changes/{change['id']}",
        json={"decision": "confirm", "reason": "Change looks correct from the evidence."},
        headers=admin_headers,
    )
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["code"] == "unverified_rules"

    verified = api.post(
        f"{BASE}/rules/{new_rule.id}/verification",
        json={"decision": "verified", "reason": "Evidence checked against page 1."},
        headers=admin_headers,
    )
    assert verified.status_code == 200, verified.text

    confirmed = api.patch(
        f"{BASE}/rule-changes/{change['id']}",
        json={"decision": "confirm", "reason": "Change looks correct from the evidence."},
        headers=admin_headers,
    )
    assert confirmed.status_code == 200, confirmed.text


def test_correcting_a_rule_withdraws_dependent_public_changes(
    api: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    old_text = "Annual income must not exceed Rs 2,50,000. Old note."
    new_text = "Annual income must not exceed Rs 2,00,000. New note."
    old_version, new_version, _ = seed_versions(api, admin_headers, old_text, new_text)
    old_rule = seed_rule(
        db_session,
        old_version,
        quote="Annual income must not exceed Rs 2,50,000.",
        category="income_threshold",
        concept_key="income_ceiling",
        fact="household.annual_income_inr",
        op="lte",
        value=amount(250000, "Rs 2,50,000"),
    )
    seed_rule(
        db_session,
        new_version,
        quote="Annual income must not exceed Rs 2,00,000.",
        category="income_threshold",
        concept_key="income_ceiling",
        fact="household.annual_income_inr",
        op="lte",
        value=amount(200000, "Rs 2,00,000"),
    )
    body = compare(api, admin_headers, old_version, new_version).json()
    change = body["changes"][0]
    confirmed = api.patch(
        f"{BASE}/rule-changes/{change['id']}",
        json={"decision": "confirm", "reason": "Change looks correct from the evidence."},
        headers=admin_headers,
    )
    assert confirmed.status_code == 200, confirmed.text

    corrected_logic = dict(old_rule.logic)
    corrected_logic["op"] = "lt"
    correction = api.patch(
        f"{BASE}/rules/{old_rule.id}",
        json={"logic": corrected_logic, "note": "Reviewer corrected the operator."},
        headers=admin_headers,
    )
    assert correction.status_code == 200, correction.text

    refreshed = api.get(f"{BASE}/rule-comparisons/{body['id']}", headers=admin_headers)
    assert refreshed.status_code == 200
    assert refreshed.json()["status"] == "blocked"
    assert refreshed.json()["requires_review"] is True
    assert refreshed.json()["changes"][0]["verification_status"] == "needs_review"


def test_no_rule_changes_produces_an_empty_set(
    api: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    old_text = "Annual income must not exceed Rs 2,50,000. Edition one."
    new_text = "Annual income must not exceed Rs 2,50,000. Edition two."
    old_version, new_version, _ = seed_versions(api, admin_headers, old_text, new_text)
    for version_id in (old_version, new_version):
        seed_rule(
            db_session,
            version_id,
            quote="Annual income must not exceed Rs 2,50,000.",
            category="income_threshold",
            concept_key="income_ceiling",
            fact="household.annual_income_inr",
            op="lte",
            value=amount(250000, "Rs 2,50,000"),
        )

    body = compare(api, admin_headers, old_version, new_version).json()

    assert body["changes"] == []
    assert body["has_substantive_change"] is False
    assert body["status"] == "draft"


def test_reviewer_confirmation_clears_review_flag(
    api: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    old_text = "No rules are stated in this synthetic edition."
    new_text = "Renewal requires attendance."
    old_version, new_version, _ = seed_versions(api, admin_headers, old_text, new_text)
    seed_rule(
        db_session,
        new_version,
        quote="Renewal requires attendance.",
        category="renewal_condition",
        concept_key="renewal_condition",
        fact="renewal.condition",
        op="matches_text",
        value={
            "type": "free_text",
            "parsed": "Renewal requires attendance.",
            "raw": "Renewal requires attendance.",
            "unit": None,
        },
    )

    body = compare(api, admin_headers, old_version, new_version).json()
    assert len(body["changes"]) == 1
    change = body["changes"][0]
    assert change["verification_status"] == "needs_review"

    reviewed = api.patch(
        f"{BASE}/rule-changes/{change['id']}",
        json={
            "decision": "confirm",
            "reason": "Reviewer confirmed the new requirement against page 1.",
            "direction": "tightened",
        },
        headers=admin_headers,
    )

    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["verification_status"] == "verified"
    assert reviewed.json()["direction"] == "tightened"
    assert reviewed.json()["review_note"].startswith("Reviewer confirmed")
    refreshed = api.get(f"{BASE}/rule-comparisons/{body['id']}", headers=admin_headers).json()
    assert refreshed["status"] == "reviewed"
    assert refreshed["requires_review"] is False
    assert api.get(f"{BASE}/audit/verify", headers=admin_headers).json()["valid"] is True


def test_comparison_is_idempotent_for_the_same_configuration(
    api: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    old_text = "Annual income must not exceed Rs 2,50,000. One."
    new_text = "Annual income must not exceed Rs 2,00,000. Two."
    old_version, new_version, _ = seed_versions(api, admin_headers, old_text, new_text)
    seed_rule(
        db_session,
        old_version,
        quote="Annual income must not exceed Rs 2,50,000.",
        category="income_threshold",
        concept_key="income_ceiling",
        fact="household.annual_income_inr",
        op="lte",
        value=amount(250000, "Rs 2,50,000"),
    )
    seed_rule(
        db_session,
        new_version,
        quote="Annual income must not exceed Rs 2,00,000.",
        category="income_threshold",
        concept_key="income_ceiling",
        fact="household.annual_income_inr",
        op="lte",
        value=amount(200000, "Rs 2,00,000"),
    )

    first = compare(api, admin_headers, old_version, new_version)
    second = compare(api, admin_headers, old_version, new_version)

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["id"] == first.json()["id"]

    listed = api.get(
        f"{BASE}/rule-comparisons",
        params={"document_id": first.json()["document_id"]},
        headers=admin_headers,
    )
    assert listed.status_code == 200
    assert listed.json()["total"] == 1


def test_invalid_comparison_requests_are_rejected(
    api: TestClient, admin_headers: dict[str, str]
) -> None:
    old_version, _new_version, _document_id = seed_versions(
        api, admin_headers, "First synthetic text.", "Second synthetic text."
    )

    missing = compare(api, admin_headers, old_version, _new_version)
    assert missing.status_code == 409
    assert missing.json()["code"] == "rules_not_extracted"

    same = compare(api, admin_headers, old_version, old_version)
    assert same.status_code == 422
    assert same.json()["code"] == "same_version"

    response = api.post(
        f"{BASE}/rule-comparisons",
        json={"from_version_id": old_version, "to_version_id": str(uuid.uuid4())},
        headers=admin_headers,
    )
    assert response.status_code == 404

    assert api.get(f"{BASE}/rule-comparisons").status_code == 401
