"""Worker process entry point.

Import path used by Docker Compose and the README::

    celery -A app.workers.celery_app.celery_app worker --loglevel=INFO
"""

from __future__ import annotations

from celery import Celery

from app.core.config import get_settings
from app.core.logging import configure_logging

settings = get_settings()
# Workers and beat use the same JSON/console handler as the API, so request and
# task faults land in one log pipeline. Celery must not replace the root handler.
configure_logging(settings)

celery_app = Celery(
    "ruletrace",
    broker=settings.effective_broker_url,
    backend=settings.effective_result_backend,
    include=[
        "app.workers.tasks.health",
        "app.workers.tasks.ingestion",
        "app.workers.tasks.rules",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    task_track_started=True,
    task_always_eager=settings.celery_task_always_eager,
    worker_hijack_root_logger=False,
    result_expires=3600,
    # Schedules are added by the ingestion module once it exists; intentionally
    # empty so no background job pretends to do domain work.
    beat_schedule={},
)
