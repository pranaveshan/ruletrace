"""Celery entry point for ingestion.

The API performs ingestion synchronously so a request returns the stored version
or the exact failure. This task exists for scheduled/background use by the
ingestion scheduler and uses the same service, so behaviour cannot diverge.
"""

from __future__ import annotations

import uuid
from datetime import date

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.core.security import AdminPrincipal
from app.modules.ingestion.extractor import PdfExtractor
from app.modules.ingestion.fetcher import ApprovedFetcher
from app.modules.ingestion.schemas import IngestRequest
from app.modules.ingestion.service import ingest_document
from app.modules.ingestion.storage import LocalDocumentStore
from app.workers.celery_app import celery_app

WORKER_PRINCIPAL = AdminPrincipal(actor_type="system", actor_ref="worker:ingestion")


@celery_app.task(name="ruletrace.ingestion.ingest_document")
def ingest_document_task(
    source_id: str,
    url: str,
    title: str | None = None,
    published_at: str | None = None,
) -> dict[str, str]:
    settings = get_settings()
    session = get_session_factory()()
    try:
        result = ingest_document(
            session,
            settings,
            WORKER_PRINCIPAL,
            uuid.UUID(source_id),
            IngestRequest(
                url=url,
                title=title,
                published_at=date.fromisoformat(published_at) if published_at else None,
            ),
            fetcher=ApprovedFetcher(settings),
            store=LocalDocumentStore(settings.document_storage_path),
            extractor=PdfExtractor(),
        )
        return {
            "outcome": result.outcome,
            "document_id": str(result.document.id),
            "version_id": str(result.version.id),
            "status": result.version.status,
        }
    finally:
        session.close()
