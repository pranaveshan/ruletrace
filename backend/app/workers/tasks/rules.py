"""Celery entry point for structured rule extraction.

The API runs extraction synchronously so a reviewer receives the run and its
candidates. This task exists for scheduled/backfill use and calls the same service.
"""

from __future__ import annotations

import uuid

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.core.security import AdminPrincipal
from app.modules.rules import service
from app.workers.celery_app import celery_app

WORKER_PRINCIPAL = AdminPrincipal(actor_type="system", actor_ref="worker:rule-extraction")


@celery_app.task(name="ruletrace.rules.extract")
def extract_rules_task(version_id: str) -> dict[str, str | int]:
    settings = get_settings()
    session = get_session_factory()()
    try:
        run, candidates, rules, created = service.extract_rules(
            session,
            settings,
            WORKER_PRINCIPAL,
            uuid.UUID(version_id),
        )
        return {
            "run_id": str(run.id),
            "status": run.status,
            "candidates": len(candidates),
            "rules": len(rules),
            "created": int(created),
        }
    finally:
        session.close()
