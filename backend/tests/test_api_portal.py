"""Integration tests for the applicant portal surface.

Covers the scheme directory, approved-source catalog, evidence access,
verified-only filtering, applicant-owned impact assessments, notifications and
the admin boundary. Fixtures are synthetic and marked fictional.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.comparison import RuleChange, RuleChangeSet
from app.models.document import Document, DocumentVersion
from app.models.extraction import ExtractionRun
from app.models.rule import Rule, RuleEvidence, RuleExtractionRun
from app.models.scheme import Scheme
from app.models.source import Source
from app.modules.legal.documents import current_versions

BASE = "/api/v1"
PASSWORD = "correct-horse-battery-9"
LEGAL = {
    "terms_of_service_version": current_versions()["terms_of_service"],
    "privacy_policy_version": current_versions()["privacy_policy"],
}


# --- seeding ---------------------------------------------------------------


def register(client: TestClient, email: str) -> tuple[str, dict[str, str]]:
    response = client.post(
        f"{BASE}/auth/register",
        json={**LEGAL, "email": email, "password": PASSWORD, "display_name": "Portal Tester"},
    )
    assert response.status_code == 201, response.text
    token = response.json()["access_token"]
    return token, {"Authorization": f"Bearer {token}"}


def seed_scheme(session: Session, key: str = "fictional-scholarship") -> Scheme:
    scheme = Scheme(
        scheme_key=key,
        name="[FICTIONAL TEST FIXTURE] Merit Scholarship",
        administering_body="Example Department",
        level="central",
        status="active",
        is_fictional=True,
    )
    session.add(scheme)
    session.flush()
    return scheme


def seed_source(
    session: Session,
    scheme: Scheme | None = None,
    *,
    approved: bool = True,
    slug: str | None = None,
) -> Source:
    now = datetime.now(UTC)
    source = Source(
        slug=slug or f"source-{uuid.uuid4().hex[:8]}",
        name="[FICTIONAL TEST FIXTURE] Example Department",
        issuing_authority="Example Department",
        jurisdiction_level="central",
        trust_tier="T1",
        source_type="notification_portal",
        base_url="https://example.gov.in",
        allowed_domains=["example.gov.in"],
        discovery_mode="manual_url",
        monitoring_status="enabled" if approved else "review_required",
        robots_policy_reviewed_at=date(2026, 1, 1) if approved else None,
        terms_review_notes="Reviewed test fixture terms." if approved else None,
        approved_at=now if approved else None,
        approved_by_ref="test-admin" if approved else None,
        is_fictional=True,
    )
    if scheme is not None:
        source.schemes.append(scheme)
    session.add(source)
    session.flush()
    return source


def seed_document(
    session: Session, source: Source, scheme: Scheme | None = None
) -> tuple[Document, DocumentVersion, DocumentVersion]:
    token = uuid.uuid4().hex[:8]
    document = Document(
        source_id=source.id,
        scheme_id=scheme.id if scheme else None,
        slug=f"notification-{token}",
        canonical_url=f"https://example.gov.in/notifications/{token}",
        title="[FICTIONAL TEST FIXTURE] Scholarship notification",
        title_source="operator",
        doc_type="notification",
        is_fictional=True,
    )
    session.add(document)
    session.flush()
    versions = [
        DocumentVersion(
            document_id=document.id,
            version_no=1,
            content_sha256=uuid.uuid4().hex + uuid.uuid4().hex,
            retrieved_at=datetime.now(UTC),
            source_url=document.canonical_url,
            final_url=document.canonical_url,
            http_status=200,
            content_type="application/pdf",
            content_length=1000,
            status="extracted",
            pipeline_version="test",
            is_current=False,
        ),
        DocumentVersion(
            document_id=document.id,
            version_no=2,
            content_sha256=uuid.uuid4().hex + uuid.uuid4().hex,
            retrieved_at=datetime.now(UTC),
            source_url=document.canonical_url,
            final_url=f"{document.canonical_url}?v=2",
            http_status=200,
            content_type="application/pdf",
            content_length=1200,
            status="extracted",
            pipeline_version="test",
            is_current=True,
        ),
    ]
    session.add_all(versions)
    session.flush()
    return document, versions[0], versions[1]


def seed_rule(
    session: Session,
    document: Document,
    version: DocumentVersion,
    *,
    scheme_key: str | None,
    status: str = "verified",
    quote: str = "Annual income must not exceed Rs 250000.",
) -> tuple[Rule, RuleEvidence]:
    now = datetime.now(UTC)
    page_run = ExtractionRun(
        version_id=version.id,
        pipeline_version="test",
        status="succeeded",
        started_at=now,
        page_count=1,
    )
    session.add(page_run)
    session.flush()
    version.latest_extraction_run_id = page_run.id
    rule_run = RuleExtractionRun(
        version_id=version.id,
        page_run_id=page_run.id,
        pipeline_version="test",
        model_name="test-model",
        model_version="1",
        prompt_version="1",
        config_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        status="succeeded",
        started_at=now,
    )
    session.add(rule_run)
    session.flush()
    rule = Rule(
        version_id=version.id,
        document_id=document.id,
        extraction_run_id=rule_run.id,
        candidate_fingerprint=uuid.uuid4().hex + uuid.uuid4().hex,
        scheme_key=scheme_key,
        category="income_threshold",
        concept_key="income_ceiling",
        rule_schema_version="1",
        subject="household.annual_income_inr",
        logic={
            "fact": "household.annual_income_inr",
            "op": "lte",
            "modality": "mandatory",
            "value": {"type": "amount_inr", "parsed": 250000, "raw": "Rs 250000", "unit": "INR"},
        },
        scope={},
        modality="mandatory",
        temporal={},
        exceptions=[],
        ambiguity_flags=[],
        evidence_quality="text",
        extraction_confidence=Decimal("0.9"),
        extraction_method="deterministic",
        verification_status=status,
        rule_fingerprint=uuid.uuid4().hex + uuid.uuid4().hex,
        is_fictional=True,
    )
    session.add(rule)
    session.flush()
    evidence = RuleEvidence(
        rule_id=rule.id,
        page_run_id=page_run.id,
        version_id=version.id,
        page_no=1,
        char_start=0,
        char_end=len(quote),
        quote=quote,
        quote_sha256=hashlib.sha256(quote.encode()).hexdigest(),
        evidence_quality="text",
        validation_state="valid",
    )
    session.add(evidence)
    session.flush()
    return rule, evidence


def seed_change(
    session: Session,
    document: Document,
    from_version: DocumentVersion,
    to_version: DocumentVersion,
    *,
    status: str = "verified",
    requires_review: bool = False,
    scheme_key: str | None = None,
    change_set_status: str = "reviewed",
) -> RuleChangeSet:
    change_set = RuleChangeSet(
        document_id=document.id,
        from_version_id=from_version.id,
        to_version_id=to_version.id,
        scheme_key=scheme_key,
        diff_pipeline_version="test-comparison",
        config_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        status=change_set_status,
        alignment_method="structured_key",
        counts={},
        has_substantive_change=True,
        requires_review=requires_review,
    )
    session.add(change_set)
    session.flush()
    before = {
        "fact": "household.annual_income_inr",
        "op": "lte",
        "modality": "mandatory",
        "value": {"type": "amount_inr", "parsed": 250000, "raw": "Rs 250000", "unit": "INR"},
    }
    after = {
        "fact": "household.annual_income_inr",
        "op": "lte",
        "modality": "mandatory",
        "value": {"type": "amount_inr", "parsed": 200000, "raw": "Rs 200000", "unit": "INR"},
    }
    snapshot = {
        "category": "income_threshold",
        "concept_key": "income_ceiling",
        "subject": "household.annual_income_inr",
        "logic": before,
        "scope": {},
        "modality": "mandatory",
        "temporal": {},
        "exceptions": [],
        "ambiguity_flags": [],
        "verification_status": "verified",
        "extraction_confidence": 0.9,
    }
    session.add(
        RuleChange(
            change_set_id=change_set.id,
            change_key="income-1",
            change_type="threshold_changed",
            dimension="parsed_value",
            concept_key="income_ceiling",
            category="income_threshold",
            before_snapshot={**snapshot, "rule_id": str(uuid.uuid4())},
            after_snapshot={
                **snapshot,
                "rule_id": str(uuid.uuid4()),
                "logic": after,
            },
            old_value={
                "fact": "household.annual_income_inr",
                "op": "lte",
                "value": before["value"],
            },
            new_value={"fact": "household.annual_income_inr", "op": "lte", "value": after["value"]},
            old_evidence=[],
            new_evidence=[],
            before_quote="Annual income must not exceed Rs 250000.",
            after_quote="Annual income must not exceed Rs 200000.",
            before_page_no=1,
            after_page_no=2,
            confidence=Decimal("0.9"),
            verification_status=status,
            direction="tightened",
            direction_basis="test",
            severity="high",
            substantive=True,
            ambiguity_flags=[],
        )
    )
    session.commit()
    return change_set


def create_profile(client: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    response = client.post(
        f"{BASE}/portal/profiles",
        json={
            "facts": {"household.annual_income_inr": 240000},
            "as_of": "2026-04-05",
            "consent_version": "2026-04-01",
            "declared": True,
            "consent": True,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


# --- tests -----------------------------------------------------------------


def test_scheme_listing_search_details_and_save(client: TestClient, db_session: Session) -> None:
    _, headers = register(client, "schemes@example.com")
    first = seed_scheme(db_session, "fictional-merit")
    second = seed_scheme(db_session, "fictional-post-matric")
    source = seed_source(db_session, first)
    seed_document(db_session, source, first)
    db_session.commit()

    listing = client.get(f"{BASE}/portal/schemes", headers=headers, params={"limit": 1})
    assert listing.status_code == 200, listing.text
    assert listing.json()["total"] == 2
    assert len(listing.json()["items"]) == 1

    search = client.get(
        f"{BASE}/portal/schemes/search", headers=headers, params={"q": "post-matric"}
    )
    assert search.status_code == 200
    assert search.json()["total"] == 1
    assert search.json()["items"][0]["id"] == str(second.id)

    detail = client.get(f"{BASE}/portal/schemes/{first.id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["source_count"] == 1
    assert detail.json()["document_count"] == 1

    saved = client.post(f"{BASE}/portal/schemes/{first.id}/save", headers=headers)
    assert saved.status_code == 201, saved.text
    assert saved.json()["saved"] is True

    again = client.post(f"{BASE}/portal/schemes/{first.id}/save", headers=headers)
    assert again.status_code == 200

    saved_list = client.get(f"{BASE}/portal/saved-schemes", headers=headers)
    assert saved_list.status_code == 200
    assert [item["scheme_id"] for item in saved_list.json()] == [str(first.id)]

    removed = client.delete(f"{BASE}/portal/schemes/{first.id}/save", headers=headers)
    assert removed.status_code == 204
    assert client.get(f"{BASE}/portal/saved-schemes", headers=headers).json() == []

    assert client.get(f"{BASE}/portal/schemes/{uuid.uuid4()}", headers=headers).status_code == 404
    assert (
        client.get(f"{BASE}/portal/schemes", headers=headers, params={"limit": 500}).status_code
        == 422
    )


def test_only_approved_sources_and_their_documents_are_visible(
    client: TestClient, db_session: Session
) -> None:
    _, headers = register(client, "sources@example.com")
    approved = seed_source(db_session, approved=True, slug="approved-source")
    hidden = seed_source(db_session, approved=False, slug="unapproved-source")
    hidden_document, _, _ = seed_document(db_session, hidden)
    db_session.commit()

    sources = client.get(f"{BASE}/portal/sources", headers=headers)
    assert sources.status_code == 200
    slugs = [item["slug"] for item in sources.json()["items"]]
    assert slugs == ["approved-source"]

    assert client.get(f"{BASE}/portal/sources/{approved.id}", headers=headers).status_code == 200
    assert client.get(f"{BASE}/portal/sources/{hidden.id}", headers=headers).status_code == 404

    documents = client.get(f"{BASE}/portal/documents", headers=headers)
    assert documents.status_code == 200
    assert documents.json()["total"] == 0
    assert (
        client.get(f"{BASE}/portal/documents/{hidden_document.id}", headers=headers).status_code
        == 404
    )


def test_documents_versions_verified_rules_and_evidence(
    client: TestClient, db_session: Session
) -> None:
    _, headers = register(client, "catalog@example.com")
    scheme = seed_scheme(db_session)
    source = seed_source(db_session, scheme)
    document, old_version, new_version = seed_document(db_session, source, scheme)
    rule, evidence = seed_rule(db_session, document, new_version, scheme_key=scheme.scheme_key)
    pending_rule, _ = seed_rule(
        db_session, document, old_version, scheme_key=scheme.scheme_key, status="needs_review"
    )
    db_session.commit()

    documents = client.get(f"{BASE}/portal/documents", headers=headers)
    assert documents.status_code == 200, documents.text
    assert documents.json()["total"] == 1
    summary = documents.json()["items"][0]
    assert summary["version_count"] == 2
    assert summary["current_version"]["id"] == str(new_version.id)

    metadata = client.get(f"{BASE}/portal/documents/{document.id}", headers=headers)
    assert metadata.status_code == 200
    assert [item["version_no"] for item in metadata.json()["versions"]] == [2, 1]

    versions = client.get(f"{BASE}/portal/documents/{document.id}/versions", headers=headers)
    assert versions.status_code == 200
    assert len(versions.json()) == 2

    version = client.get(f"{BASE}/portal/document-versions/{new_version.id}", headers=headers)
    assert version.status_code == 200
    assert version.json()["document_id"] == str(document.id)

    evidence_response = client.get(
        f"{BASE}/portal/document-versions/{new_version.id}/evidence", headers=headers
    )
    assert evidence_response.status_code == 200, evidence_response.text
    assert evidence_response.json()[0]["quote"] == evidence.quote

    rules = client.get(f"{BASE}/portal/rules", headers=headers)
    assert rules.status_code == 200
    assert rules.json()["total"] == 1
    assert rules.json()["items"][0]["id"] == str(rule.id)

    assert client.get(f"{BASE}/portal/rules/{rule.id}", headers=headers).status_code == 200
    assert client.get(f"{BASE}/portal/rules/{pending_rule.id}", headers=headers).status_code == 404
    rule_evidence = client.get(f"{BASE}/portal/rules/{rule.id}/evidence", headers=headers)
    assert rule_evidence.status_code == 200
    assert len(rule_evidence.json()) == 1

    assert (
        client.get(
            f"{BASE}/portal/document-versions/{new_version.id}/evidence",
            headers=headers,
            params={"rule_id": str(pending_rule.id)},
        ).status_code
        == 404
    )


def test_only_verified_rule_changes_are_listed(client: TestClient, db_session: Session) -> None:
    _, headers = register(client, "changes@example.com")
    scheme = seed_scheme(db_session)
    source = seed_source(db_session, scheme)
    document, old_version, new_version = seed_document(db_session, source, scheme)
    verified = seed_change(
        db_session, document, old_version, new_version, scheme_key=scheme.scheme_key
    )
    hidden = seed_change(
        db_session,
        document,
        old_version,
        new_version,
        status="needs_review",
        scheme_key=scheme.scheme_key,
    )
    assert hidden.id != verified.id

    response = client.get(f"{BASE}/portal/rule-changes", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["total"] == 1
    item = response.json()["items"][0]
    assert item["change_set_id"] == str(verified.id)
    assert item["direction"] == "tightened"
    assert item["before_quote"] == "Annual income must not exceed Rs 250000."

    filtered = client.get(
        f"{BASE}/portal/rule-changes", headers=headers, params={"direction": "relaxed"}
    )
    assert filtered.json()["total"] == 0


def test_user_impact_assessment_history_and_ownership(
    client: TestClient, db_session: Session
) -> None:
    _, owner_headers = register(client, "owner@example.com")
    _, stranger_headers = register(client, "stranger@example.com")
    profile = create_profile(client, owner_headers)

    scheme = seed_scheme(db_session)
    source = seed_source(db_session, scheme)
    document, old_version, new_version = seed_document(db_session, source, scheme)
    change_set = seed_change(
        db_session, document, old_version, new_version, scheme_key=scheme.scheme_key
    )

    response = client.post(
        f"{BASE}/portal/impact-assessments",
        json={"profile_id": profile["id"], "change_set_id": str(change_set.id)},
        headers=owner_headers,
    )
    assert response.status_code == 201, response.text
    assessment = response.json()
    assert assessment["outcome_class"] == "potentially_affected_adverse"
    assert "household.annual_income_inr" not in assessment["outcome_reason"]

    history = client.get(f"{BASE}/portal/impact-assessments", headers=owner_headers)
    assert history.status_code == 200
    assert history.json()["total"] == 1
    assert history.json()["items"][0]["id"] == assessment["id"]

    assert (
        client.get(
            f"{BASE}/portal/impact-assessments/{assessment['id']}", headers=stranger_headers
        ).status_code
        == 404
    )
    assert (
        client.get(f"{BASE}/portal/profiles/{profile['id']}", headers=stranger_headers).status_code
        == 404
    )
    assert (
        client.post(
            f"{BASE}/portal/impact-assessments",
            json={"profile_id": profile["id"], "change_set_id": str(change_set.id)},
            headers=stranger_headers,
        ).status_code
        == 404
    )

    corrected = client.patch(
        f"{BASE}/portal/profiles/{profile['id']}",
        json={"facts": {"household.annual_income_inr": 180000}, "note": "Income corrected"},
        headers=owner_headers,
    )
    assert corrected.status_code == 200
    assert corrected.json()["facts"]["household.annual_income_inr"] == 180000


def test_reviewed_change_set_notifies_saved_scheme_owner(
    client: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    _, headers = register(client, "notify@example.com")
    scheme = seed_scheme(db_session)
    source = seed_source(db_session, scheme)
    document, old_version, new_version = seed_document(db_session, source, scheme)
    change_set = seed_change(
        db_session,
        document,
        old_version,
        new_version,
        status="needs_review",
        requires_review=True,
        scheme_key=scheme.scheme_key,
    )
    assert (
        client.post(f"{BASE}/portal/schemes/{scheme.id}/save", headers=headers).status_code == 201
    )

    change_id = db_session.scalar(
        select(RuleChange.id).where(RuleChange.change_set_id == change_set.id)
    )
    assert change_id is not None

    review = client.patch(
        f"{BASE}/rule-changes/{change_id}",
        json={"decision": "confirm", "reason": "Evidence checked against the notification."},
        headers=admin_headers,
    )
    assert review.status_code == 200, review.text

    notifications = client.get(f"{BASE}/notifications", headers=headers)
    assert notifications.status_code == 200, notifications.text
    assert notifications.json()["total"] == 1
    assert notifications.json()["unread_count"] == 1
    notification = notifications.json()["items"][0]
    assert notification["kind"] == "rule_change_reviewed"
    assert notification["read_at"] is None
    # The link must target the change itself, not the comparison-set id.
    assert notification["link"] == f"/changes/{change_id}"

    unread = client.get(f"{BASE}/notifications", headers=headers, params={"unread_only": True})
    assert unread.json()["total"] == 1

    read = client.post(f"{BASE}/notifications/{notification['id']}/read", headers=headers)
    assert read.status_code == 200
    assert read.json()["read_at"] is not None
    assert (
        client.get(f"{BASE}/notifications", headers=headers, params={"unread_only": True}).json()[
            "total"
        ]
        == 0
    )

    # Another account cannot see or mark this notification.
    _, stranger = register(client, "notify-stranger@example.com")
    assert client.get(f"{BASE}/notifications", headers=stranger).json()["total"] == 0
    assert (
        client.post(f"{BASE}/notifications/{notification['id']}/read", headers=stranger).status_code
        == 404
    )


def test_only_reviewed_change_sets_are_public(client: TestClient, db_session: Session) -> None:
    _, headers = register(client, "draft-reader@example.com")
    scheme = seed_scheme(db_session)
    source = seed_source(db_session, scheme)
    document, old_version, new_version = seed_document(db_session, source, scheme)
    draft_set = seed_change(
        db_session,
        document,
        old_version,
        new_version,
        scheme_key=scheme.scheme_key,
        change_set_status="draft",
    )
    change_id = db_session.scalar(
        select(RuleChange.id).where(RuleChange.change_set_id == draft_set.id)
    )

    listing = client.get(f"{BASE}/portal/rule-changes", headers=headers)
    assert listing.status_code == 200, listing.text
    assert listing.json()["total"] == 0
    assert client.get(f"{BASE}/portal/rule-changes/{change_id}", headers=headers).status_code == 404


def test_scheme_evidence_counts_exclude_unapproved_sources(
    client: TestClient, db_session: Session
) -> None:
    _, headers = register(client, "counts@example.com")
    scheme = seed_scheme(db_session)
    approved = seed_source(db_session, scheme, slug="approved-source")
    seed_document(db_session, approved, scheme)
    pending = seed_source(db_session, scheme, approved=False, slug="pending-source")
    seed_document(db_session, pending, scheme)
    db_session.commit()

    detail = client.get(f"{BASE}/portal/schemes/{scheme.id}", headers=headers)

    assert detail.status_code == 200, detail.text
    assert detail.json()["source_count"] == 1
    assert detail.json()["document_count"] == 1
    assert [item["slug"] for item in detail.json()["sources"]] == ["approved-source"]


def test_applicant_assessment_rejects_unpublished_or_unverified_sets(
    client: TestClient, db_session: Session
) -> None:
    _, headers = register(client, "assessment-gate@example.com")
    profile = create_profile(client, headers)
    scheme = seed_scheme(db_session)
    source = seed_source(db_session, scheme)
    document, old_version, new_version = seed_document(db_session, source, scheme)
    draft_set = seed_change(
        db_session,
        document,
        old_version,
        new_version,
        scheme_key=scheme.scheme_key,
        change_set_status="draft",
    )

    draft = client.post(
        f"{BASE}/portal/impact-assessments",
        json={"profile_id": profile["id"], "change_set_id": str(draft_set.id)},
        headers=headers,
    )
    assert draft.status_code == 404, draft.text
    assert draft.json()["code"] == "change_set_not_published"

    rejected_set = seed_change(
        db_session,
        document,
        old_version,
        new_version,
        scheme_key=scheme.scheme_key,
        status="rejected",
    )
    rejected = client.post(
        f"{BASE}/portal/impact-assessments",
        json={"profile_id": profile["id"], "change_set_id": str(rejected_set.id)},
        headers=headers,
    )
    assert rejected.status_code == 409, rejected.text
    assert rejected.json()["code"] == "no_verified_changes"


def test_rejecting_every_change_creates_no_notification(
    client: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    _, headers = register(client, "rejected-notify@example.com")
    scheme = seed_scheme(db_session)
    source = seed_source(db_session, scheme)
    document, old_version, new_version = seed_document(db_session, source, scheme)
    change_set = seed_change(
        db_session,
        document,
        old_version,
        new_version,
        status="pending",
        change_set_status="draft",
        requires_review=True,
        scheme_key=scheme.scheme_key,
    )
    assert (
        client.post(f"{BASE}/portal/schemes/{scheme.id}/save", headers=headers).status_code == 201
    )
    change_id = db_session.scalar(
        select(RuleChange.id).where(RuleChange.change_set_id == change_set.id)
    )

    review = client.patch(
        f"{BASE}/rule-changes/{change_id}",
        json={"decision": "reject", "reason": "Quoted wording does not support the change."},
        headers=admin_headers,
    )
    assert review.status_code == 200, review.text

    notifications = client.get(f"{BASE}/notifications", headers=headers)
    assert notifications.status_code == 200
    assert notifications.json()["total"] == 0


def test_admin_audit_log_access_and_filters(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    _, user_headers = register(client, "audit-reader@example.com")
    assert client.get(f"{BASE}/admin/audit-events", headers=user_headers).status_code == 403

    response = client.get(
        f"{BASE}/admin/audit-events",
        headers=admin_headers,
        params={"action": "auth.registered", "limit": 10},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] >= 1
    assert all(item["action"] == "auth.registered" for item in body["items"])
    assert all("password" not in item["changes"] for item in body["items"])
