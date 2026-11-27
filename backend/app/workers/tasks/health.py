"""Diagnostic tasks.

These tasks verify that the broker and worker are functioning. They perform no
document processing and make no claims about scheme rules.
"""

from __future__ import annotations

from typing import Any

from app.workers.celery_app import celery_app


@celery_app.task(name="ruletrace.health.ping")
def ping() -> dict[str, Any]:
    """Return a constant payload; used by smoke tests and monitoring."""
    return {"status": "ok", "service": "ruletrace-worker"}
