"""Local SQLite demo environment with fictional RuleTrace records.

This is development tooling, not production seed data. Every scheme, source and
document is marked fictional, uses reserved ``example`` hostnames, and is clearly
labelled in the interface. Passwords below are local demo credentials only.
"""

from __future__ import annotations

import hashlib
import os
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401  (register all models on Base.metadata)
from app.core.security import AdminPrincipal
from app.models.associations import source_scheme
from app.models.base import Base
from app.models.comparison import RuleChange, RuleChangeSet
from app.models.document import Document, DocumentVersion
from app.models.extraction import DocumentPage, ExtractionRun
from app.models.portal import Notification, SavedScheme
from app.models.rule import Rule, RuleEvidence, RuleExtractionRun
from app.models.scheme import Scheme
from app.models.source import Source
from app.models.user import AppUser
from app.modules.auth.schemas import RegisterRequest
from app.modules.auth.service import register_user
from app.modules.impact import service as impact_service
from app.modules.impact.schemas import AssessmentRequest, ProfileCreate

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "var" / "ruletrace-dev.db"
DEMO_EMAIL = "applicant@ruletrace.local"
ADMIN_EMAIL = "admin@ruletrace.local"
FIXTURE = "[FICTIONAL TEST FIXTURE]"


def _demo_password() -> str:
    """Return the local demo password supplied by the operator.

    There is deliberately no default: a checked-in demo password is a released
    credential, even when the accounts are fictional.
    """
    password = os.environ.get("RULETRACE_DEMO_PASSWORD")
    if not password or len(password) < 12:
        raise RuntimeError(
            "Set RULETRACE_DEMO_PASSWORD to at least 12 characters before seeding the demo."
        )
    return password


def make_session_factory(db_path: Path = DB_PATH) -> sessionmaker[Session]:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def create_schema(factory: sessionmaker[Session]) -> None:
    engine = factory.kw["bind"]
    Base.metadata.create_all(engine)


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


def _amount(value: int, raw: str) -> dict[str, Any]:
    return {"type": "amount_inr", "parsed": value, "raw": raw, "unit": "INR"}


def _condition(fact: str, op: str, value: dict[str, Any]) -> dict[str, Any]:
    return {"fact": fact, "op": op, "modality": "mandatory", "value": value}


def _snapshot(
    logic: dict[str, Any], *, category: str, concept: str, subject: str
) -> dict[str, Any]:
    return {
        "rule_id": str(uuid.uuid4()),
        "category": category,
        "concept_key": concept,
        "subject": subject,
        "logic": logic,
        "scope": {},
        "modality": "mandatory",
        "temporal": {},
        "exceptions": [],
        "ambiguity_flags": [],
        "verification_status": "verified",
        "extraction_confidence": 0.9,
    }


def _evidence(quote: str, page: int) -> list[dict[str, Any]]:
    return [
        {
            "evidence_id": str(uuid.uuid4()),
            "page_no": page,
            "char_start": 0,
            "char_end": len(quote),
            "quote": quote,
            "quote_sha256": _hash(quote),
            "quality": "text",
            "validation_state": "valid",
        }
    ]


def _scheme(
    session: Session,
    key: str,
    name: str,
    body: str,
    *,
    level: str = "central",
    state: str | None = None,
) -> Scheme:
    scheme = Scheme(
        scheme_key=key,
        name=f"{FIXTURE} {name}",
        administering_body=f"{FIXTURE} {body}",
        level=level,
        state_code=state,
        status="active",
        is_fictional=True,
    )
    session.add(scheme)
    session.flush()
    return scheme


def _source(
    session: Session,
    slug: str,
    name: str,
    *,
    approved: bool,
    schemes: list[Scheme],
) -> Source:
    now = _now()
    source = Source(
        slug=slug,
        name=f"{FIXTURE} {name}",
        issuing_authority=f"{FIXTURE} Department of Example Education",
        jurisdiction_level="central",
        trust_tier="T1" if approved else "T2",
        source_type="notification_portal",
        base_url="https://notifications.education.example.gov.in",
        allowed_domains=["education.example.gov.in"],
        discovery_mode="manual_url",
        monitoring_interval_minutes=720,
        max_concurrency=1,
        allowed_content_types=["application/pdf", "text/html"],
        monitoring_status="enabled" if approved else "review_required",
        robots_policy_reviewed_at=date(2026, 10, 1) if approved else None,
        terms_review_notes=(
            "Fictional demonstration source. Approved only for local interface testing."
            if approved
            else None
        ),
        approved_by_ref="demo-seed" if approved else None,
        approved_at=now if approved else None,
        is_fictional=True,
    )
    session.add(source)
    session.flush()
    for scheme in schemes:
        session.execute(source_scheme.insert().values(source_id=source.id, scheme_id=scheme.id))
    return source


def _document(
    session: Session,
    source: Source,
    scheme: Scheme,
    *,
    slug: str,
    title: str,
    versions: list[tuple[str, date]],
) -> tuple[Document, list[DocumentVersion]]:
    document = Document(
        source_id=source.id,
        scheme_id=scheme.id,
        slug=slug,
        canonical_url=f"https://notifications.education.example.gov.in/{slug}.pdf",
        title=f"{FIXTURE} {title}",
        title_source="operator",
        doc_type="notification",
        is_fictional=True,
    )
    session.add(document)
    session.flush()

    created: list[DocumentVersion] = []
    for index, (text, published_at) in enumerate(versions, start=1):
        version = DocumentVersion(
            document_id=document.id,
            version_no=index,
            content_sha256=_hash(f"{slug}-{index}-{text}"),
            retrieved_at=_now() - timedelta(days=(len(versions) - index) * 30),
            source_url=document.canonical_url,
            final_url=f"{document.canonical_url}?v={index}",
            http_status=200,
            content_type="application/pdf",
            content_length=len(text),
            published_at=published_at,
            published_at_source="operator",
            status="extracted",
            page_count=1,
            ocr_page_count=0,
            pipeline_version="demo-ingestion-v1",
            is_current=index == len(versions),
        )
        session.add(version)
        session.flush()

        page_run = ExtractionRun(
            version_id=version.id,
            pipeline_version="demo-ingestion-v1",
            status="succeeded",
            started_at=version.retrieved_at,
            finished_at=version.retrieved_at + timedelta(minutes=1),
            page_count=1,
        )
        session.add(page_run)
        session.flush()
        version.latest_extraction_run_id = page_run.id
        session.add(
            DocumentPage(
                extraction_run_id=page_run.id,
                version_id=version.id,
                page_no=1,
                text=text,
                char_count=len(text),
                extraction_method="pdf_text",
            )
        )
        session.flush()
        created.append(version)
    return document, created


def _rule(
    session: Session,
    document: Document,
    version: DocumentVersion,
    scheme: Scheme,
    *,
    concept: str,
    category: str,
    subject: str,
    logic: dict[str, Any],
    quote: str,
    status: str,
    page_run_id: uuid.UUID,
) -> Rule:
    run = RuleExtractionRun(
        version_id=version.id,
        page_run_id=page_run_id,
        pipeline_version="demo-rule-v1",
        model_name="ruletrace-deterministic-rules",
        model_version="1.0.0",
        prompt_version="demo-patterns-v1",
        config_hash=_hash(f"{version.id}-{concept}-{status}"),
        status="succeeded",
        started_at=version.retrieved_at + timedelta(minutes=2),
        finished_at=version.retrieved_at + timedelta(minutes=3),
    )
    session.add(run)
    session.flush()
    rule = Rule(
        version_id=version.id,
        document_id=document.id,
        extraction_run_id=run.id,
        candidate_fingerprint=_hash(f"{run.id}-{concept}"),
        scheme_key=scheme.scheme_key,
        category=category,
        concept_key=concept,
        rule_schema_version="1.0",
        subject=subject,
        logic=logic,
        scope={},
        modality="mandatory",
        temporal={},
        exceptions=[],
        ambiguity_flags=[],
        evidence_quality="text",
        extraction_confidence=Decimal("0.91"),
        extraction_method="deterministic",
        verification_status=status,
        verified_at=_now() if status == "verified" else None,
        verified_by_ref="demo-reviewer" if status == "verified" else None,
        review_note=(
            "Demo fixture verified against the quoted fictional notification."
            if status == "verified"
            else None
        ),
        rule_fingerprint=_hash(f"{version.id}-{concept}-rule"),
        revision_no=1,
        is_fictional=True,
    )
    session.add(rule)
    session.flush()
    start = max(0, version_text(session, version).find(quote))
    session.add(
        RuleEvidence(
            rule_id=rule.id,
            page_run_id=page_run_id,
            version_id=version.id,
            page_no=1,
            char_start=start,
            char_end=start + len(quote),
            quote=quote,
            quote_sha256=_hash(quote),
            evidence_quality="text",
            validation_state="valid",
            validated_at=_now(),
        )
    )
    session.flush()
    return rule


def version_text(session: Session, version: DocumentVersion) -> str:
    text = session.scalar(
        select(DocumentPage.text)
        .where(DocumentPage.version_id == version.id)
        .order_by(DocumentPage.page_no)
    )
    return text or ""


def _snapshot_change(
    session: Session,
    document: Document,
    old_version: DocumentVersion,
    new_version: DocumentVersion,
    scheme: Scheme,
    *,
    status: str,
    change_status: str,
    requires_review: bool,
    concept: str,
    category: str,
    subject: str,
    old_quote: str,
    new_quote: str,
    old_amount: int,
    new_amount: int,
) -> RuleChangeSet:
    change_set = RuleChangeSet(
        document_id=document.id,
        from_version_id=old_version.id,
        to_version_id=new_version.id,
        scheme_key=scheme.scheme_key,
        diff_pipeline_version="demo-comparison-v1",
        config_hash=_hash(f"{document.id}-{old_version.id}-{new_version.id}"),
        status=change_status,
        alignment_method="structured_key",
        counts={"total": 1, "verified": 1 if status == "verified" else 0},
        has_substantive_change=True,
        requires_review=requires_review,
    )
    session.add(change_set)
    session.flush()
    if category == "eligible_courses":
        before_courses = ["science", "technology", "engineering", "mathematics"]
        after_courses = ["science", "technology", "engineering", "mathematics", "medicine"]
        before_logic = {
            "fact": subject,
            "op": "in",
            "modality": "mandatory",
            "value": {
                "type": "enum_set",
                "parsed": before_courses,
                "raw": "science, technology, engineering and mathematics",
                "unit": None,
            },
        }
        after_logic = {
            "fact": subject,
            "op": "in",
            "modality": "mandatory",
            "value": {
                "type": "enum_set",
                "parsed": after_courses,
                "raw": "science, technology, engineering, mathematics and medicine",
                "unit": None,
            },
        }
        old_value = {"fact": subject, "op": "in", "value": before_logic["value"]}
        new_value = {"fact": subject, "op": "in", "value": after_logic["value"]}
        change_type = "enum_set_changed"
        direction = "relaxed"
    else:
        before_logic = _condition(subject, "lte", _amount(old_amount, f"Rs {old_amount:,}"))
        after_logic = _condition(subject, "lte", _amount(new_amount, f"Rs {new_amount:,}"))
        old_value = {
            "fact": subject,
            "op": "lte",
            "value": _amount(old_amount, f"Rs {old_amount:,}"),
        }
        new_value = {
            "fact": subject,
            "op": "lte",
            "value": _amount(new_amount, f"Rs {new_amount:,}"),
        }
        change_type = "threshold_changed"
        direction = "tightened"

    session.add(
        RuleChange(
            change_set_id=change_set.id,
            change_key=f"{concept}-1",
            change_type=change_type,
            dimension="parsed_value",
            concept_key=concept,
            category=category,
            before_snapshot=_snapshot(
                before_logic, category=category, concept=concept, subject=subject
            ),
            after_snapshot=_snapshot(
                after_logic, category=category, concept=concept, subject=subject
            ),
            old_value=old_value,
            new_value=new_value,
            old_evidence=_evidence(old_quote, 1),
            new_evidence=_evidence(new_quote, 1),
            before_quote=old_quote,
            after_quote=new_quote,
            before_page_no=1,
            after_page_no=1,
            confidence=Decimal("0.94"),
            verification_status=status,
            direction=direction,
            direction_basis="numeric_threshold" if category != "eligible_courses" else "enum_set",
            severity="high",
            substantive=True,
            ambiguity_flags=[],
            reviewed_at=_now() if status == "verified" else None,
            reviewed_by_ref="demo-reviewer" if status == "verified" else None,
            review_note=(
                "Both quotations checked by a reviewer." if status == "verified" else None
            ),
        )
    )
    session.flush()
    return change_set


def seed_demo(session: Session) -> None:
    if session.scalar(select(func.count()).select_from(AppUser)) > 0:
        return

    demo_password = _demo_password()
    applicant, _, _ = register_user(
        session,
        RegisterRequest(
            email=DEMO_EMAIL,
            password=demo_password,
            display_name="Demo Applicant",
        ),
    )
    admin, _, _ = register_user(
        session,
        RegisterRequest(
            email=ADMIN_EMAIL,
            password=demo_password,
            display_name="Demo Reviewer",
        ),
    )
    admin.role = "admin"
    session.commit()

    merit = _scheme(
        session,
        "merit-support-grant",
        "Merit Support Grant",
        "Example Department of School Education",
    )
    stem = _scheme(
        session,
        "rural-stem-fellowship",
        "Rural STEM Fellowship",
        "Example Council for Science and Research",
    )
    post_matric = _scheme(
        session,
        "post-matric-maintenance",
        "Post-Matric Maintenance Allowance",
        "Example State Directorate of Education",
    )

    portal = _source(
        session,
        "example-education-notifications",
        "Example Education Notification Portal",
        approved=True,
        schemes=[merit, stem],
    )
    state_source = _source(
        session,
        "example-state-directorate",
        "Example State Directorate Notices",
        approved=True,
        schemes=[post_matric],
    )
    pending_source = _source(
        session,
        "example-pending-notices",
        "Example Pending Notice Board",
        approved=False,
        schemes=[stem],
    )
    session.commit()

    merit_doc, merit_versions = _document(
        session,
        portal,
        merit,
        slug="merit-support-grant-2026",
        title="Merit Support Grant notification 2026",
        versions=[
            (
                "1. Income limit. The annual household income shall not exceed Rs 2,50,000. "
                "2. Applications must be submitted through the school portal.",
                date(2026, 4, 2),
            ),
            (
                "1. Income limit. The annual household income shall not exceed Rs 2,00,000. "
                "2. Applications must be submitted through the school portal.",
                date(2026, 10, 18),
            ),
        ],
    )

    stem_doc, stem_versions = _document(
        session,
        portal,
        stem,
        slug="rural-stem-fellowship-2026",
        title="Rural STEM Fellowship guidelines",
        versions=[
            (
                "Eligible courses include undergraduate programmes in science, technology, "
                "engineering and mathematics.",
                date(2026, 3, 12),
            ),
            (
                "Eligible courses include undergraduate programmes in science, technology, "
                "engineering, mathematics and medicine.",
                date(2026, 9, 30),
            ),
        ],
    )

    post_doc, post_versions = _document(
        session,
        state_source,
        post_matric,
        slug="post-matric-maintenance-2026",
        title="Post-Matric Maintenance Allowance circular",
        versions=[
            (
                "The annual household income shall not exceed Rs 2,50,000. "
                "Renewal requires attendance of at least 75 percent.",
                date(2026, 6, 5),
            )
        ],
    )

    draft_doc, draft_versions = _document(
        session,
        portal,
        merit,
        slug="merit-support-grant-corrigendum",
        title="Merit Support Grant draft corrigendum",
        versions=[
            (
                "The annual household income shall not exceed Rs 2,00,000.",
                date(2026, 10, 18),
            ),
            (
                "The annual household income shall not exceed Rs 1,80,000.",
                date(2026, 11, 20),
            ),
        ],
    )

    merit_run = session.scalar(
        select(ExtractionRun).where(ExtractionRun.version_id == merit_versions[1].id)
    )
    post_run = session.scalar(
        select(ExtractionRun).where(ExtractionRun.version_id == post_versions[0].id)
    )
    assert merit_run is not None and post_run is not None

    merit_quote = "The annual household income shall not exceed Rs 2,00,000."
    merit_rule = _rule(
        session,
        merit_doc,
        merit_versions[1],
        merit,
        concept="income_ceiling",
        category="income_threshold",
        subject="household.annual_income_inr",
        logic=_condition("household.annual_income_inr", "lte", _amount(200000, "Rs 2,00,000")),
        quote=merit_quote,
        status="verified",
        page_run_id=merit_run.id,
    )

    pending_quote = "Renewal requires attendance of at least 75 percent."
    _rule(
        session,
        post_doc,
        post_versions[0],
        post_matric,
        concept="renewal_attendance",
        category="renewal_condition",
        subject="renewal.attendance_percent",
        logic={
            "fact": "renewal.attendance_percent",
            "op": "gte",
            "modality": "mandatory",
            "value": {"type": "number", "parsed": 75, "raw": "75 percent", "unit": "percent"},
        },
        quote=pending_quote,
        status="needs_review",
        page_run_id=post_run.id,
    )
    session.commit()

    merit_change_set = _snapshot_change(
        session,
        merit_doc,
        merit_versions[0],
        merit_versions[1],
        merit,
        status="verified",
        change_status="reviewed",
        requires_review=False,
        concept="income_ceiling",
        category="income_threshold",
        subject="household.annual_income_inr",
        old_quote="The annual household income shall not exceed Rs 2,50,000.",
        new_quote="The annual household income shall not exceed Rs 2,00,000.",
        old_amount=250000,
        new_amount=200000,
    )
    stem_change_set = _snapshot_change(
        session,
        stem_doc,
        stem_versions[0],
        stem_versions[1],
        stem,
        status="verified",
        change_status="reviewed",
        requires_review=False,
        concept="eligible_courses",
        category="eligible_courses",
        subject="course.field",
        old_quote="engineering and mathematics.",
        new_quote="engineering, mathematics and medicine.",
        old_amount=0,
        new_amount=0,
    )
    _snapshot_change(
        session,
        draft_doc,
        draft_versions[0],
        draft_versions[1],
        merit,
        status="needs_review",
        change_status="draft",
        requires_review=True,
        concept="income_ceiling",
        category="income_threshold",
        subject="household.annual_income_inr",
        old_quote="The annual household income shall not exceed Rs 2,00,000.",
        new_quote="The annual household income shall not exceed Rs 1,80,000.",
        old_amount=200000,
        new_amount=180000,
    )
    session.commit()

    merit_change = session.scalar(
        select(RuleChange).where(RuleChange.change_set_id == merit_change_set.id)
    )
    stem_change = session.scalar(
        select(RuleChange).where(RuleChange.change_set_id == stem_change_set.id)
    )
    assert merit_change is not None and stem_change is not None

    session.add_all(
        [
            SavedScheme(user_id=applicant.id, scheme_id=merit.id),
            SavedScheme(user_id=applicant.id, scheme_id=stem.id),
            Notification(
                user_id=applicant.id,
                kind="rule_change_reviewed",
                title="Rule change reviewed: Merit Support Grant",
                body=(
                    "The income ceiling for a scheme you saved has been reviewed. "
                    "Both official quotations and page references are available."
                ),
                link=f"/changes/{merit_change.id}",
                dedupe_key=f"demo:{merit_change_set.id}",
            ),
            Notification(
                user_id=applicant.id,
                kind="rule_change_reviewed",
                title="Rule change reviewed: Rural STEM Fellowship",
                body="The eligible course scope for a scheme you saved has been reviewed.",
                link=f"/changes/{stem_change.id}",
                dedupe_key=f"demo:{stem_change_set.id}",
                read_at=_now() - timedelta(days=2),
            ),
        ]
    )
    session.commit()

    principal = AdminPrincipal(actor_type="user", actor_ref=f"user:{applicant.id}")
    profile = impact_service.create_profile(
        session,
        principal,
        ProfileCreate(
            facts={"household.annual_income_inr": 240000},
            as_of=date(2026, 11, 1),
            consent_version="demo-v1",
            declared=True,
            consent=True,
        ),
        owner_ref=principal.actor_ref,
    )
    impact_service.create_assessment(
        session,
        principal,
        AssessmentRequest(profile_id=profile.id, change_set_id=merit_change_set.id),
    )
    session.commit()

    print("Seeded fictional RuleTrace demo data.")
    print(f"Applicant: {DEMO_EMAIL}")
    print(f"Administrator: {ADMIN_EMAIL}")
    print("Password: the value supplied in RULETRACE_DEMO_PASSWORD")
    print("Pending source:", pending_source.slug)
    print("Verified rule:", merit_rule.id)


def seed_database(db_path: Path = DB_PATH) -> sessionmaker[Session]:
    factory = make_session_factory(db_path)
    create_schema(factory)
    with factory() as session:
        seed_demo(session)
    return factory


if __name__ == "__main__":
    seed_database()
