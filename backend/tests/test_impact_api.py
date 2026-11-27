"""Integration tests for applicant profiles and impact assessment.

Synthetic document versions and change sets are seeded directly; the assessment
itself goes through the real HTTP endpoints and SQLite session.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.comparison import RuleChange, RuleChangeSet
from app.models.document import Document, DocumentVersion
from app.models.source import Source

BASE = "/api/v1"

FORBIDDEN_KEYS = {
    "eligible",
    "eligibility",
    "approved",
    "approval",
    "probability",
    "chance",
    "rank",
    "qualifies",
    "qualified",
    "guaranteed",
}


def amount(parsed: int, raw: str) -> dict[str, Any]:
    return {"type": "amount_inr", "parsed": parsed, "raw": raw, "unit": "INR"}


def condition(fact: str, op: str, parsed: Any, kind: str = "amount_inr") -> dict[str, Any]:
    return {
        "fact": fact,
        "op": op,
        "modality": "mandatory",
        "value": {"type": kind, "parsed": parsed, "raw": str(parsed), "unit": None},
    }


def group(operator: str, *children: dict[str, Any]) -> dict[str, Any]:
    return {"operator": operator, "children": list(children)}


def first_fact(logic: dict[str, Any] | None) -> str | None:
    if not isinstance(logic, dict):
        return None
    if isinstance(logic.get("fact"), str):
        return logic["fact"]
    for child in logic.get("children") or []:
        found = first_fact(child)
        if found is not None:
            return found
    return None


def snapshot(
    logic: dict[str, Any], *, category: str, concept: str, exceptions: list[Any] | None = None
) -> dict[str, Any]:
    return {
        "rule_id": str(uuid.uuid4()),
        "category": category,
        "concept_key": concept,
        "subject": first_fact(logic),
        "logic": logic,
        "scope": {},
        "modality": "mandatory",
        "temporal": {},
        "exceptions": exceptions or [],
        "ambiguity_flags": [],
        "verification_status": "verified",
        "extraction_confidence": 0.9,
    }


def evidence(quote: str, page: int) -> list[dict[str, Any]]:
    return [
        {
            "evidence_id": str(uuid.uuid4()),
            "page_no": page,
            "char_start": 0,
            "char_end": len(quote),
            "quote": quote,
            "quote_sha256": "0" * 64,
            "quality": "text",
            "validation_state": "valid",
        }
    ]


def seed_source(session: Session) -> Source:
    source = Source(
        slug=f"example-source-{uuid.uuid4().hex[:8]}",
        name="[FICTIONAL TEST FIXTURE] Example department",
        issuing_authority="Example department",
        jurisdiction_level="central",
        trust_tier="T1",
        source_type="notification_portal",
        base_url="https://example.gov.in",
        allowed_domains=["example.gov.in"],
        discovery_mode="manual_url",
        monitoring_status="review_required",
        is_fictional=True,
    )
    session.add(source)
    session.flush()
    return source


def seed_change_set(
    session: Session, changes: list[dict[str, Any]]
) -> tuple[RuleChangeSet, DocumentVersion, DocumentVersion]:
    source = seed_source(session)
    document = Document(
        source_id=source.id,
        slug=f"notification-{uuid.uuid4().hex[:8]}",
        canonical_url=f"https://example.gov.in/notifications/{uuid.uuid4().hex[:8]}",
        title="[FICTIONAL TEST FIXTURE] Scholarship notification",
        title_source="operator",
        doc_type="notification",
        is_fictional=True,
    )
    session.add(document)
    session.flush()

    old_version = DocumentVersion(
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
    )
    new_version = DocumentVersion(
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
    )
    session.add_all([old_version, new_version])
    session.flush()

    change_set = RuleChangeSet(
        document_id=document.id,
        from_version_id=old_version.id,
        to_version_id=new_version.id,
        diff_pipeline_version="test-comparison",
        config_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        status="draft",
        alignment_method="structured_key",
        counts={},
        has_substantive_change=True,
        requires_review=False,
    )
    session.add(change_set)
    session.flush()

    for index, spec in enumerate(changes):
        session.add(
            RuleChange(
                change_set_id=change_set.id,
                change_key=f"change-{index}",
                change_type=spec.get("change_type", "threshold_changed"),
                dimension="parsed_value",
                concept_key=spec.get("concept_key", "income_ceiling"),
                category=spec.get("category", "income_threshold"),
                before_snapshot=spec.get("before_snapshot"),
                after_snapshot=spec.get("after_snapshot"),
                old_value=spec.get("old_value"),
                new_value=spec.get("new_value"),
                old_evidence=spec.get("old_evidence", []),
                new_evidence=spec.get("new_evidence", []),
                before_quote=spec.get("before_quote"),
                after_quote=spec.get("after_quote"),
                before_page_no=1 if spec.get("old_evidence") else None,
                after_page_no=2 if spec.get("new_evidence") else None,
                confidence=Decimal("0.9"),
                verification_status=spec.get("verification_status", "verified"),
                direction=spec.get("direction", "tightened"),
                direction_basis="test",
                severity=spec.get("severity", "high"),
                substantive=spec.get("substantive", True),
                ambiguity_flags=[],
            )
        )
    session.commit()
    return change_set, old_version, new_version


def threshold_change(
    old_amount: int, new_amount: int, *, status: str = "verified"
) -> dict[str, Any]:
    before = condition("household.annual_income_inr", "lte", old_amount)
    after = condition("household.annual_income_inr", "lte", new_amount)
    return {
        "before_snapshot": snapshot(before, category="income_threshold", concept="income_ceiling"),
        "after_snapshot": snapshot(after, category="income_threshold", concept="income_ceiling"),
        "old_value": {
            "fact": "household.annual_income_inr",
            "op": "lte",
            "value": amount(old_amount, f"Rs {old_amount}"),
        },
        "new_value": {
            "fact": "household.annual_income_inr",
            "op": "lte",
            "value": amount(new_amount, f"Rs {new_amount}"),
        },
        "old_evidence": evidence(f"Annual income must not exceed Rs {old_amount}.", 1),
        "new_evidence": evidence(f"Annual income must not exceed Rs {new_amount}.", 2),
        "before_quote": f"Annual income must not exceed Rs {old_amount}.",
        "after_quote": f"Annual income must not exceed Rs {new_amount}.",
        "verification_status": status,
    }


def create_profile(
    api: TestClient,
    headers: dict[str, str],
    facts: dict[str, Any],
    *,
    consent: bool = True,
    declared: bool = True,
) -> dict[str, Any]:
    response = api.post(
        f"{BASE}/profiles",
        json={
            "facts": facts,
            "as_of": "2026-04-05",
            "consent_version": "2026-04-01",
            "declared": declared,
            "consent": consent,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def assess(
    api: TestClient,
    headers: dict[str, str],
    profile_id: str,
    change_set_id: str,
    *,
    saved_scholarship_id: str | None = None,
) -> Any:
    payload: dict[str, Any] = {
        "profile_id": profile_id,
        "change_set_id": change_set_id,
    }
    if saved_scholarship_id is not None:
        payload["saved_scholarship_id"] = saved_scholarship_id
    return api.post(f"{BASE}/impact-assessments", json=payload, headers=headers)


def all_keys(payload: Any) -> set[str]:
    keys: set[str] = set()
    if isinstance(payload, dict):
        keys |= set(payload)
        for value in payload.values():
            keys |= all_keys(value)
    elif isinstance(payload, list):
        for item in payload:
            keys |= all_keys(item)
    return keys


def test_threshold_tightening_reports_adverse_impact_with_both_evidences(
    client: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    change_set, _old, new_version = seed_change_set(db_session, [threshold_change(250000, 200000)])
    profile = create_profile(client, admin_headers, {"household.annual_income_inr": 240000})

    response = assess(client, admin_headers, profile["id"], str(change_set.id))

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["outcome"] == "potentially_affected"
    assert body["outcome_class"] == "potentially_affected_adverse"
    assert body["requires_review"] is False
    assert body["rules_evaluated"] == 1
    assert body["rules_unknown"] == 0
    assert body["facts_used"] == ["household.annual_income_inr"]
    assert body["official_source_url"] == new_version.final_url

    factor = body["factors"][0]
    assert factor["evaluation_before"] == "true"
    assert factor["evaluation_after"] == "false"
    assert factor["contribution"] == "primary"

    change = body["affected_changes"][0]
    assert change["old_value"]["value"]["parsed"] == 250000
    assert change["new_value"]["value"]["parsed"] == 200000
    assert change["before_evidence"][0]["quote"] == "Annual income must not exceed Rs 250000."
    assert change["after_evidence"][0]["quote"] == "Annual income must not exceed Rs 200000."
    assert change["before_evidence"][0]["page_no"] == 1
    assert change["after_evidence"][0]["page_no"] == 2

    assert body["disclaimer"]["version"] == "2026-11-25"
    assert "does not decide eligibility" in body["disclaimer"]["text"]
    assert "change set only" in body["scope_note"]
    assert body["explanation"]
    assert FORBIDDEN_KEYS.isdisjoint(all_keys(body))
    # The declared income value must not be copied into the explanation.
    assert "240000" not in body["explanation"]
    assert "Rs 250000" in body["explanation"]
    assert "Rs 200000" in body["explanation"]

    stored = client.get(f"{BASE}/impact-assessments/{body['id']}", headers=admin_headers)
    assert stored.status_code == 200
    assert stored.json()["outcome"] == body["outcome"]
    assert client.get(f"{BASE}/audit/verify", headers=admin_headers).json()["valid"] is True


def test_threshold_boundaries_are_inclusive(
    client: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    change_set, _old, _new = seed_change_set(db_session, [threshold_change(250000, 200000)])

    at_new_ceiling = create_profile(client, admin_headers, {"household.annual_income_inr": 200000})
    boundary = assess(client, admin_headers, at_new_ceiling["id"], str(change_set.id)).json()
    assert boundary["outcome"] == "no_identified_impact"
    assert boundary["factors"][0]["evaluation_before"] == "true"
    assert boundary["factors"][0]["evaluation_after"] == "true"

    just_above = create_profile(client, admin_headers, {"household.annual_income_inr": 200001})
    over = assess(client, admin_headers, just_above["id"], str(change_set.id)).json()
    assert over["outcome"] == "potentially_affected"
    assert over["outcome_class"] == "potentially_affected_adverse"


def test_missing_information_is_insufficient_not_unaffected(
    client: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    before = group(
        "ALL",
        condition("household.annual_income_inr", "lte", 250000),
        condition("applicant.category_code", "in", ["SC"], kind="enum_set"),
    )
    after = group(
        "ALL",
        condition("household.annual_income_inr", "lte", 200000),
        condition("applicant.category_code", "in", ["SC"], kind="enum_set"),
    )
    change_set, _old, _new = seed_change_set(
        db_session,
        [
            {
                "before_snapshot": snapshot(
                    before, category="income_threshold", concept="income_ceiling"
                ),
                "after_snapshot": snapshot(
                    after, category="income_threshold", concept="income_ceiling"
                ),
                "old_value": {"value": amount(250000, "Rs 2,50,000")},
                "new_value": {"value": amount(200000, "Rs 2,00,000")},
                "old_evidence": evidence("Previous combined condition.", 1),
                "new_evidence": evidence("Updated combined condition.", 2),
            }
        ],
    )
    profile = create_profile(client, admin_headers, {"household.annual_income_inr": 220000})

    saved = client.post(
        f"{BASE}/profiles/{profile['id']}/saved-scholarships",
        json={"label": "Example scholarship 2026", "change_set_id": str(change_set.id)},
        headers=admin_headers,
    )
    assert saved.status_code == 201, saved.text

    body = assess(
        client,
        admin_headers,
        profile["id"],
        str(change_set.id),
        saved_scholarship_id=saved.json()["id"],
    ).json()

    assert body["outcome"] == "insufficient_information"
    assert body["outcome_class"] == "undetermined"
    assert body["requires_review"] is False
    assert any(
        item.get("fact") == "applicant.category_code" and item["state"] == "missing"
        for item in body["unknowns"]
    )
    assert body["factors"][0]["evaluation_before"] == "unknown"


def test_contradictory_conditions_produce_no_identified_impact(
    client: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    before = group(
        "ALL",
        condition("household.annual_income_inr", "lte", 250000),
        condition("applicant.category_code", "in", ["SC"], kind="enum_set"),
    )
    after = group(
        "ALL",
        condition("household.annual_income_inr", "lte", 200000),
        condition("applicant.category_code", "in", ["SC"], kind="enum_set"),
    )
    change_set, _old, _new = seed_change_set(
        db_session,
        [
            {
                "before_snapshot": snapshot(
                    before, category="income_threshold", concept="income_ceiling"
                ),
                "after_snapshot": snapshot(
                    after, category="income_threshold", concept="income_ceiling"
                ),
            }
        ],
    )
    profile = create_profile(
        client,
        admin_headers,
        {"household.annual_income_inr": 220000, "applicant.category_code": "OBC"},
    )

    body = assess(client, admin_headers, profile["id"], str(change_set.id)).json()

    assert body["outcome"] == "no_identified_impact"
    assert body["factors"][0]["evaluation_before"] == "false"
    assert body["factors"][0]["evaluation_after"] == "false"


def test_unverified_change_requires_human_review(
    client: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    change_set, _old, _new = seed_change_set(
        db_session, [threshold_change(250000, 200000, status="needs_review")]
    )
    profile = create_profile(client, admin_headers, {"household.annual_income_inr": 250000})

    body = assess(client, admin_headers, profile["id"], str(change_set.id)).json()

    assert body["outcome"] == "requires_human_review"
    assert body["requires_review"] is True
    assert body["factors"][0]["contribution"] == "unknown_source"
    assert any(item["state"] == "needs_official_confirmation" for item in body["unknowns"])


def test_editorial_only_change_has_no_impact(
    client: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    before = condition("household.annual_income_inr", "lte", 250000)
    change_set, _old, _new = seed_change_set(
        db_session,
        [
            {
                "change_type": "editorial_change",
                "substantive": False,
                "before_snapshot": snapshot(
                    before, category="income_threshold", concept="income_ceiling"
                ),
                "after_snapshot": snapshot(
                    before, category="income_threshold", concept="income_ceiling"
                ),
            }
        ],
    )
    profile = create_profile(client, admin_headers, {"household.annual_income_inr": 240000})

    body = assess(client, admin_headers, profile["id"], str(change_set.id)).json()

    assert body["outcome"] == "no_identified_impact"
    assert body["factors"] == []
    assert body["affected_changes"] == []


def test_profile_correction_and_deletion(
    client: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    profile = create_profile(client, admin_headers, {"household.annual_income_inr": 220000})

    corrected = client.patch(
        f"{BASE}/profiles/{profile['id']}",
        json={"facts": {"household.annual_income_inr": 180000}, "note": "Income was out of date."},
        headers=admin_headers,
    )
    assert corrected.status_code == 200, corrected.text
    assert corrected.json()["facts"]["household.annual_income_inr"] == 180000
    assert corrected.json().get("facts_hash", True)

    deleted = client.delete(f"{BASE}/profiles/{profile['id']}", headers=admin_headers)
    assert deleted.status_code == 200
    assert deleted.json()["deleted_at"] is not None
    assert client.get(f"{BASE}/profiles/{profile['id']}", headers=admin_headers).status_code == 404
    assert client.get(f"{BASE}/audit/verify", headers=admin_headers).json()["valid"] is True


def test_profile_validation_rejects_unknown_and_unsafe_values(
    client: TestClient, admin_headers: dict[str, str]
) -> None:
    unknown = client.post(
        f"{BASE}/profiles",
        json={
            "facts": {"applicant.full_name": "Example"},
            "consent_version": "2026-04-01",
            "declared": True,
            "consent": True,
        },
        headers=admin_headers,
    )
    assert unknown.status_code == 422
    assert unknown.json()["code"] == "fact_not_in_vocabulary"

    nested = client.post(
        f"{BASE}/profiles",
        json={
            "facts": {"household.annual_income_inr": {"value": 100}},
            "consent_version": "2026-04-01",
            "declared": True,
            "consent": True,
        },
        headers=admin_headers,
    )
    assert nested.status_code == 422
    assert nested.json()["code"] == "invalid_fact_value"

    no_consent = client.post(
        f"{BASE}/profiles",
        json={
            "facts": {"household.annual_income_inr": 220000},
            "consent_version": "2026-04-01",
            "declared": True,
            "consent": False,
        },
        headers=admin_headers,
    )
    assert no_consent.status_code == 422
    assert no_consent.json()["code"] == "consent_required"

    invalid_enum = client.post(
        f"{BASE}/profiles",
        json={
            "facts": {"applicant.category_code": "SOMETHING_ELSE"},
            "consent_version": "2026-04-01",
            "declared": True,
            "consent": True,
        },
        headers=admin_headers,
    )
    assert invalid_enum.status_code == 422
    assert invalid_enum.json()["code"] == "invalid_fact_value"


def test_saved_scholarship_must_belong_to_the_profile(
    client: TestClient, admin_headers: dict[str, str], db_session: Session
) -> None:
    change_set, _old, _new = seed_change_set(db_session, [threshold_change(250000, 200000)])
    profile_one = create_profile(client, admin_headers, {"household.annual_income_inr": 240000})
    profile_two = create_profile(client, admin_headers, {"household.annual_income_inr": 240000})

    saved = client.post(
        f"{BASE}/profiles/{profile_one['id']}/saved-scholarships",
        json={"label": "Tracked scholarship", "change_set_id": str(change_set.id)},
        headers=admin_headers,
    )
    assert saved.status_code == 201

    mismatch = assess(
        client,
        admin_headers,
        profile_two["id"],
        str(change_set.id),
        saved_scholarship_id=saved.json()["id"],
    )
    assert mismatch.status_code == 422
    assert mismatch.json()["code"] == "saved_scholarship_mismatch"

    listed = client.get(
        f"{BASE}/profiles/{profile_one['id']}/saved-scholarships", headers=admin_headers
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1


def test_methodology_is_public_and_has_no_verdict_language(
    client: TestClient,
) -> None:
    response = client.get(f"{BASE}/impact/methodology")
    assert response.status_code == 200
    body = response.json()
    assert body["methodology_version"] == "impact-v1"
    assert "no_identified_impact" in body["outcomes"]
    joined = " ".join(body["prohibited_outputs"])
    assert "eligibility" in joined.lower()


def test_assessment_requires_admin_for_profile_data(client: TestClient) -> None:
    assert client.post(f"{BASE}/impact-assessments", json={}).status_code == 401
    assert client.get(f"{BASE}/profiles").status_code == 401
