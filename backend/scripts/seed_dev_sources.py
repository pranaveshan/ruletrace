"""Seed development-only fictional source and scheme fixtures.

Every record is prefixed ``[FICTIONAL TEST FIXTURE]``, carries ``is_fictional``,
and uses reserved ``example`` hostnames. The script refuses to run in production.

Run from ``backend/`` after ``alembic upgrade head``::

    python -m scripts.seed_dev_sources
"""

from __future__ import annotations

import sys
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.core.security import AdminPrincipal
from app.models.scheme import Scheme
from app.models.source import Source
from app.modules.sources import service
from app.modules.sources.schemas import ApprovalRequest, SchemeCreate, SourceCreate

PRINCIPAL = AdminPrincipal(actor_type="script", actor_ref="seed-dev-sources")
FIXTURE_PREFIX = "[FICTIONAL TEST FIXTURE]"
REVIEW_NOTE = (
    "Fictional fixture only. No robots or terms review was performed; this record "
    "must never be treated as a real government source."
)

FICTIONAL_SCHEMES: list[dict[str, Any]] = [
    {
        "scheme_key": "fixture-example-state-scholarship",
        "name": f"{FIXTURE_PREFIX} Example State Scholarship",
        "administering_body": f"{FIXTURE_PREFIX} Example State Department of Education",
        "level": "state",
        "state_code": "XX",
        "status": "active",
        "is_fictional": True,
    },
    {
        "scheme_key": "fixture-example-central-fellowship",
        "name": f"{FIXTURE_PREFIX} Example Central Fellowship",
        "administering_body": f"{FIXTURE_PREFIX} Example Ministry of Education",
        "level": "central",
        "state_code": None,
        "status": "active",
        "is_fictional": True,
    },
]

FICTIONAL_SOURCES: list[dict[str, Any]] = [
    {
        "slug": "fixture-example-state-scholarship-portal",
        "name": f"{FIXTURE_PREFIX} Example State Scholarship Portal",
        "issuing_authority": f"{FIXTURE_PREFIX} Example State Department of Education",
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
        "terms_review_notes": REVIEW_NOTE,
        "is_fictional": True,
        "scheme_keys": ["fixture-example-state-scholarship"],
        "approve": True,
    },
    {
        "slug": "fixture-example-central-fellowship-page",
        "name": f"{FIXTURE_PREFIX} Example Central Fellowship Notices",
        "issuing_authority": f"{FIXTURE_PREFIX} Example Ministry of Education",
        "jurisdiction_level": "central",
        "state_code": None,
        "trust_tier": "T2",
        "source_type": "department_website",
        "base_url": "https://fellowships.example.ac.in/notifications",
        "allowed_domains": ["example.ac.in"],
        "discovery_mode": "listing_page",
        "listing_urls": {"urls": ["https://fellowships.example.ac.in/notifications"]},
        "monitoring_interval_minutes": 1440,
        "robots_policy_reviewed_at": "2026-11-01",
        "terms_review_notes": REVIEW_NOTE,
        "is_fictional": True,
        "scheme_keys": ["fixture-example-central-fellowship"],
        "approve": False,
    },
]


def seed() -> int:
    settings = get_settings()
    if settings.is_production:
        print("Refusing to seed fictional fixtures when APP_ENV=production.", file=sys.stderr)
        return 1

    session = get_session_factory()()
    created_schemes = 0
    created_sources = 0
    try:
        schemes: dict[str, Scheme] = {}
        for spec in FICTIONAL_SCHEMES:
            existing = session.scalars(
                select(Scheme).where(Scheme.scheme_key == spec["scheme_key"])
            ).first()
            if existing is not None:
                schemes[spec["scheme_key"]] = existing
                continue
            scheme = service.create_scheme(session, PRINCIPAL, SchemeCreate(**spec))
            schemes[scheme.scheme_key] = scheme
            created_schemes += 1

        for spec in FICTIONAL_SOURCES:
            existing_source = session.scalars(
                select(Source).where(Source.slug == spec["slug"])
            ).first()
            if existing_source is not None:
                continue

            payload_data = {key: value for key, value in spec.items() if key != "scheme_keys"}
            approve = bool(payload_data.pop("approve", False))
            scheme_ids = [schemes[key].id for key in spec["scheme_keys"]]
            payload = SourceCreate(**payload_data, initial_scheme_ids=scheme_ids)
            source = service.create_source(session, settings, PRINCIPAL, payload)
            if approve:
                service.approve_source(
                    session,
                    settings,
                    PRINCIPAL,
                    source.id,
                    ApprovalRequest(
                        reason=(
                            "Fictional development fixture. Approval is simulated for UI work only."
                        )
                    ),
                )
            created_sources += 1

        print(
            f"Seeded {created_schemes} fictional scheme(s) and {created_sources} "
            "fictional source(s). All records are marked is_fictional=true."
        )
        print("These are not real government sources and must not be presented as such.")
        return 0
    except OperationalError as exc:
        print(
            "Database schema is not ready. Run 'alembic upgrade head' first.",
            file=sys.stderr,
        )
        print(str(exc), file=sys.stderr)
        return 2
    except SQLAlchemyError as exc:
        session.rollback()
        print(f"Seeding failed: {exc}", file=sys.stderr)
        return 3
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(seed())
