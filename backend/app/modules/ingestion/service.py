"""Document ingestion, versioning and safe reprocessing."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import PurePosixPath
from urllib.parse import urlparse

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import AdminPrincipal
from app.models.document import Document, DocumentArtifact, DocumentVersion
from app.models.extraction import DocumentPage, ExtractionRun
from app.models.ingestion import IngestionAttempt
from app.models.scheme import Scheme
from app.models.source import Source
from app.modules.audit.service import record_event
from app.modules.ingestion.errors import IngestionError
from app.modules.ingestion.extractor import ExtractionError, PdfExtractor
from app.modules.ingestion.fetcher import ApprovedFetcher, FetchError
from app.modules.ingestion.schemas import (
    ArtifactRead,
    DocumentDetail,
    DocumentListResponse,
    DocumentRead,
    ExtractionRunRead,
    IngestRequest,
    PageRead,
    VersionDetail,
    VersionRead,
    VersionSummary,
)
from app.modules.ingestion.storage import LocalDocumentStore, StorageError


@dataclass
class IngestionResult:
    outcome: str
    document: Document
    version: DocumentVersion
    attempt: IngestionAttempt


def _now() -> datetime:
    return datetime.now(UTC)


def _find_version_by_hash(
    session: Session, source_id: uuid.UUID, sha256: str
) -> tuple[Document, DocumentVersion] | None:
    row = session.execute(
        select(Document, DocumentVersion)
        .join(DocumentVersion, DocumentVersion.document_id == Document.id)
        .where(Document.source_id == source_id, DocumentVersion.content_sha256 == sha256)
        .order_by(DocumentVersion.version_no.desc())
        .limit(1)
    ).first()
    if row is None:
        return None
    return row[0], row[1]


def _touch_source(source: Source, when: datetime, sha256: str) -> None:
    source.last_successful_check_at = when
    source.last_observed_document_sha256 = sha256


def _title_from_url(url: str) -> str:
    name = PurePosixPath(urlparse(url).path).name
    stem = name.rsplit(".", 1)[0] if "." in name else name
    cleaned = " ".join(stem.replace("_", " ").replace("-", " ").split())
    return (cleaned or "Untitled document")[:200]


def _sanitize_title(value: str) -> str:
    return " ".join(value.replace("\x00", "").split())[:500]


def _unique_slug(session: Session, source_id: uuid.UUID, base: str) -> str:
    candidate = base[:150]
    for suffix in range(0, 50):
        slug = candidate if suffix == 0 else f"{candidate}-{suffix + 1}"
        exists = session.scalar(
            select(func.count())
            .select_from(Document)
            .where(Document.source_id == source_id, Document.slug == slug)
        )
        if not exists:
            return slug
    raise IngestionError(409, "slug_conflict", "No unique document slug could be allocated.")


def _resolve_scheme(session: Session, scheme_key: str | None) -> Scheme | None:
    if not scheme_key:
        return None
    scheme = session.scalars(select(Scheme).where(Scheme.scheme_key == scheme_key)).first()
    if scheme is None:
        raise IngestionError(422, "scheme_not_found", "No scheme exists with that key.")
    return scheme


def _reject_attempt(
    session: Session,
    *,
    source_id: uuid.UUID,
    requested_url: str,
    code: str,
    detail: str,
    started_at: datetime,
) -> IngestionAttempt:
    attempt = IngestionAttempt(
        id=uuid.uuid4(),
        source_id=source_id,
        requested_url=requested_url,
        outcome="rejected",
        error_code=code,
        error_detail=detail,
        attempt_count=0,
        started_at=started_at,
        finished_at=_now(),
    )
    session.add(attempt)
    session.commit()
    return attempt


def ingest_document(
    session: Session,
    settings: Settings,
    principal: AdminPrincipal,
    source_id: uuid.UUID,
    payload: IngestRequest,
    *,
    fetcher: ApprovedFetcher,
    store: LocalDocumentStore,
    extractor: PdfExtractor,
) -> IngestionResult:
    source = session.get(Source, source_id)
    if source is None:
        raise IngestionError(404, "source_not_found", "No source exists with that id.")
    if source.monitoring_status != "enabled":
        raise IngestionError(
            409,
            "source_not_enabled",
            "Only an approved, enabled source may be ingested.",
        )

    started_at = _now()
    try:
        scheme = _resolve_scheme(session, payload.scheme_key)
    except IngestionError as exc:
        _reject_attempt(
            session,
            source_id=source.id,
            requested_url=payload.url,
            code=exc.code,
            detail=exc.detail,
            started_at=started_at,
        )
        raise

    try:
        fetched = fetcher.fetch(payload.url, list(source.allowed_domains))
    except FetchError as exc:
        outcome = "rejected" if exc.status_code in (413, 415, 422) else "fetch_failed"
        attempt = IngestionAttempt(
            id=uuid.uuid4(),
            source_id=source.id,
            requested_url=payload.url,
            final_url=exc.final_url,
            outcome=outcome,
            http_status=exc.http_status,
            error_code=exc.code,
            error_detail=exc.detail,
            attempt_count=exc.attempts,
            started_at=started_at,
            finished_at=_now(),
        )
        session.add(attempt)
        session.commit()
        raise IngestionError(exc.status_code, exc.code, exc.detail, attempt_id=attempt.id) from exc

    content = fetched.content
    if len(content) > settings.max_document_bytes:
        attempt = IngestionAttempt(
            id=uuid.uuid4(),
            source_id=source.id,
            requested_url=payload.url,
            final_url=fetched.final_url,
            outcome="rejected",
            http_status=fetched.http_status,
            bytes_received=len(content),
            content_type=fetched.content_type,
            error_code="document_too_large",
            error_detail="The document exceeds the configured size limit.",
            attempt_count=fetched.attempts,
            started_at=started_at,
            finished_at=_now(),
        )
        session.add(attempt)
        session.commit()
        raise IngestionError(
            413,
            "document_too_large",
            "The document exceeds the configured size limit.",
            attempt_id=attempt.id,
        )

    sha256 = hashlib.sha256(content).hexdigest()
    retrieved_at = _now()

    existing = _find_version_by_hash(session, source.id, sha256)
    if existing is not None:
        document, version = existing
        attempt = IngestionAttempt(
            id=uuid.uuid4(),
            source_id=source.id,
            document_id=document.id,
            version_id=version.id,
            requested_url=payload.url,
            final_url=fetched.final_url,
            outcome="duplicate",
            http_status=fetched.http_status,
            bytes_received=len(content),
            content_type=fetched.content_type,
            sha256=sha256,
            attempt_count=fetched.attempts,
            started_at=started_at,
            finished_at=_now(),
        )
        _touch_source(source, retrieved_at, sha256)
        session.add(attempt)
        session.commit()
        return IngestionResult("duplicate", document, version, attempt)

    document = session.scalars(
        select(Document).where(
            Document.source_id == source.id, Document.canonical_url == payload.url
        )
    ).first()
    created_document = False

    if document is None:
        if payload.title:
            title, title_source = _sanitize_title(payload.title), "operator"
        else:
            title, title_source = _title_from_url(fetched.final_url), "url"

        document = Document(
            id=uuid.uuid4(),
            source_id=source.id,
            scheme_id=scheme.id if scheme else None,
            slug=_unique_slug(
                session,
                source.id,
                payload.document_slug
                or f"doc-{hashlib.sha256(payload.url.encode('utf-8')).hexdigest()[:12]}",
            ),
            canonical_url=payload.url,
            title=title,
            title_source=title_source,
            doc_type=payload.doc_type,
            is_fictional=payload.is_fictional,
        )
        session.add(document)
        session.flush()
        created_document = True
        record_event(
            session,
            actor_type=principal.actor_type,
            actor_ref=principal.actor_ref,
            action="document.created",
            target_type="document",
            target_id=document.id,
            source_id=source.id,
            changes={
                "title": document.title,
                "title_source": document.title_source,
                "canonical_url": document.canonical_url,
            },
        )
    elif scheme is not None and document.scheme_id is None:
        document.scheme_id = scheme.id

    try:
        storage_key = store.write(content, sha256)
    except StorageError as exc:
        attempt = IngestionAttempt(
            id=uuid.uuid4(),
            source_id=source.id,
            document_id=document.id,
            requested_url=payload.url,
            final_url=fetched.final_url,
            outcome="storage_error",
            http_status=fetched.http_status,
            bytes_received=len(content),
            content_type=fetched.content_type,
            sha256=sha256,
            error_code=exc.code,
            error_detail=exc.detail,
            attempt_count=fetched.attempts,
            started_at=started_at,
            finished_at=_now(),
        )
        session.add(attempt)
        session.commit()
        raise IngestionError(
            500,
            exc.code,
            "The document could not be stored; no version was created.",
            attempt_id=attempt.id,
        ) from exc

    session.execute(select(Document.id).where(Document.id == document.id).with_for_update())
    last_version = session.scalars(
        select(DocumentVersion)
        .where(DocumentVersion.document_id == document.id)
        .order_by(DocumentVersion.version_no.desc())
        .limit(1)
    ).first()
    version_no = (last_version.version_no + 1) if last_version else 1

    session.execute(
        update(DocumentVersion)
        .where(
            DocumentVersion.document_id == document.id,
            DocumentVersion.is_current.is_(True),
        )
        .values(is_current=False)
    )

    version = DocumentVersion(
        id=uuid.uuid4(),
        document_id=document.id,
        version_no=version_no,
        content_sha256=sha256,
        retrieved_at=retrieved_at,
        source_url=payload.url,
        final_url=fetched.final_url,
        http_status=fetched.http_status,
        http_etag=fetched.etag[:200] if fetched.etag else None,
        http_last_modified=fetched.last_modified[:100] if fetched.last_modified else None,
        content_type=fetched.content_type,
        content_length=len(content),
        published_at=payload.published_at,
        published_at_source="operator" if payload.published_at else "unknown",
        status="pending",
        page_count=0,
        ocr_page_count=0,
        pdf_metadata={},
        pipeline_version=settings.ingestion_pipeline_version,
        is_current=True,
        supersedes_version_id=last_version.id if last_version else None,
    )
    session.add(version)
    session.flush()

    session.add(
        DocumentArtifact(
            id=uuid.uuid4(),
            version_id=version.id,
            kind="pdf",
            storage_key=storage_key,
            sha256=sha256,
            size_bytes=len(content),
            content_type=fetched.content_type,
        )
    )

    run = ExtractionRun(
        id=uuid.uuid4(),
        version_id=version.id,
        pipeline_version=settings.ingestion_pipeline_version,
        status="failed",
        started_at=_now(),
        page_count=0,
        ocr_page_count=0,
    )
    attempt_outcome = "extraction_failed"
    audit_error: str | None = None

    # The run row must exist before page rows reference it (PostgreSQL enforces
    # the foreign key; SQLite used in tests does not by default).
    session.add(run)
    session.flush()

    try:
        result = extractor.extract(content, settings)
        for page in result.pages:
            session.add(
                DocumentPage(
                    extraction_run_id=run.id,
                    version_id=version.id,
                    page_no=page.page_no,
                    text=page.text,
                    char_count=len(page.text),
                    is_scanned=page.is_scanned,
                    extraction_method="pdf_text",
                )
            )
        run.status = "succeeded"
        run.page_count = result.page_count
        run.ocr_page_count = result.ocr_page_count
        version.page_count = result.page_count
        version.ocr_page_count = result.ocr_page_count
        version.status = "ocr_required" if result.ocr_page_count else "extracted"
        version.pdf_metadata = result.pdf_metadata
        version.latest_extraction_run_id = run.id
        attempt_outcome = "created"

        if created_document and document.title_source == "url" and result.pdf_metadata.get("title"):
            document.title = _sanitize_title(str(result.pdf_metadata["title"]))
            document.title_source = "pdf_metadata"

    except ExtractionError as exc:
        run.status = "failed"
        run.error_code = exc.code
        run.error_detail = exc.detail
        version.status = "extraction_failed"
        version.extraction_error_code = exc.code
        version.extraction_error_detail = exc.detail
        version.latest_extraction_run_id = None
        audit_error = exc.code
    except Exception:
        run.status = "failed"
        run.error_code = "extraction_internal_error"
        run.error_detail = "Unexpected extraction failure."
        version.status = "extraction_failed"
        version.extraction_error_code = "extraction_internal_error"
        version.extraction_error_detail = "Unexpected extraction failure."
        version.latest_extraction_run_id = None
        audit_error = "extraction_internal_error"

    run.finished_at = _now()
    session.add(run)

    _touch_source(source, retrieved_at, sha256)
    attempt = IngestionAttempt(
        id=uuid.uuid4(),
        source_id=source.id,
        document_id=document.id,
        version_id=version.id,
        requested_url=payload.url,
        final_url=fetched.final_url,
        outcome=attempt_outcome,
        http_status=fetched.http_status,
        bytes_received=len(content),
        content_type=fetched.content_type,
        sha256=sha256,
        error_code=version.extraction_error_code,
        error_detail=version.extraction_error_detail,
        attempt_count=fetched.attempts,
        started_at=started_at,
        finished_at=_now(),
    )
    session.add(attempt)

    record_event(
        session,
        actor_type=principal.actor_type,
        actor_ref=principal.actor_ref,
        action="document.version_stored"
        if run.status == "succeeded"
        else "document.extraction_failed",
        target_type="document_version",
        target_id=version.id,
        source_id=source.id,
        changes={
            "document_id": document.id,
            "version_no": version.version_no,
            "sha256": sha256,
            "status": version.status,
            "page_count": version.page_count,
            "ocr_page_count": version.ocr_page_count,
            "error_code": audit_error,
        },
    )

    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        existing = _find_version_by_hash(session, source.id, sha256)
        if existing is None:
            raise IngestionError(
                409,
                "ingestion_conflict",
                "A concurrent ingestion conflicted; retry the request.",
            ) from None
        document, version = existing
        _touch_source(source, _now(), sha256)
        duplicate = IngestionAttempt(
            id=uuid.uuid4(),
            source_id=source.id,
            document_id=document.id,
            version_id=version.id,
            requested_url=payload.url,
            final_url=fetched.final_url,
            outcome="duplicate",
            http_status=fetched.http_status,
            bytes_received=len(content),
            content_type=fetched.content_type,
            sha256=sha256,
            attempt_count=fetched.attempts,
            started_at=started_at,
            finished_at=_now(),
        )
        session.add(duplicate)
        session.commit()
        return IngestionResult("duplicate", document, version, duplicate)

    return IngestionResult("created", document, version, attempt)


# --- safe reprocessing -----------------------------------------------------


@dataclass
class ReprocessResult:
    outcome: str
    version: DocumentVersion
    run: ExtractionRun


def reprocess_version(
    session: Session,
    settings: Settings,
    principal: AdminPrincipal,
    version_id: uuid.UUID,
    *,
    store: LocalDocumentStore,
    extractor: PdfExtractor,
) -> ReprocessResult:
    version = session.get(DocumentVersion, version_id)
    if version is None:
        raise IngestionError(404, "version_not_found", "No document version exists with that id.")
    document = session.get(Document, version.document_id)
    source = session.get(Source, document.source_id) if document else None
    if source is None:
        raise IngestionError(409, "source_unavailable", "The owning source is unavailable.")
    if source.monitoring_status != "enabled":
        raise IngestionError(409, "source_not_enabled", "Reprocessing requires an enabled source.")

    artifact = session.scalars(
        select(DocumentArtifact)
        .where(DocumentArtifact.version_id == version.id, DocumentArtifact.kind == "pdf")
        .order_by(DocumentArtifact.created_at.desc())
        .limit(1)
    ).first()
    if artifact is None:
        raise IngestionError(409, "artifact_missing", "No stored artifact exists for this version.")

    try:
        data = store.read(artifact.storage_key, artifact.sha256)
    except StorageError as exc:
        raise IngestionError(409, exc.code, exc.detail) from exc

    run = ExtractionRun(
        id=uuid.uuid4(),
        version_id=version.id,
        pipeline_version=settings.ingestion_pipeline_version,
        status="failed",
        started_at=_now(),
        page_count=0,
        ocr_page_count=0,
    )
    session.add(run)
    session.flush()

    try:
        result = extractor.extract(data, settings)
    except ExtractionError as exc:
        run.error_code = exc.code
        run.error_detail = exc.detail
        run.finished_at = _now()
        record_event(
            session,
            actor_type=principal.actor_type,
            actor_ref=principal.actor_ref,
            action="document.reprocess_failed",
            target_type="document_version",
            target_id=version.id,
            source_id=source.id,
            changes={"error_code": exc.code},
            reason="Reprocessing failed; previous extraction output is retained.",
        )
        session.commit()
        return ReprocessResult("failed", version, run)

    for page in result.pages:
        session.add(
            DocumentPage(
                extraction_run_id=run.id,
                version_id=version.id,
                page_no=page.page_no,
                text=page.text,
                char_count=len(page.text),
                is_scanned=page.is_scanned,
                extraction_method="pdf_text",
            )
        )

    run.status = "succeeded"
    run.page_count = result.page_count
    run.ocr_page_count = result.ocr_page_count
    run.finished_at = _now()
    session.add(run)

    version.page_count = result.page_count
    version.ocr_page_count = result.ocr_page_count
    version.status = "ocr_required" if result.ocr_page_count else "extracted"
    version.pdf_metadata = result.pdf_metadata
    version.latest_extraction_run_id = run.id
    version.extraction_error_code = None
    version.extraction_error_detail = None

    record_event(
        session,
        actor_type=principal.actor_type,
        actor_ref=principal.actor_ref,
        action="document.reprocessed",
        target_type="document_version",
        target_id=version.id,
        source_id=source.id,
        changes={
            "extraction_run_id": run.id,
            "page_count": run.page_count,
            "ocr_page_count": run.ocr_page_count,
            "pipeline_version": settings.ingestion_pipeline_version,
        },
        reason="Re-extracted from the stored artifact; raw content unchanged.",
    )
    session.commit()
    return ReprocessResult("succeeded", version, run)


# --- read models -----------------------------------------------------------


def _version_summary(version: DocumentVersion) -> VersionSummary:
    return VersionSummary.model_validate(version)


def build_version_read(session: Session, version: DocumentVersion) -> VersionRead:
    artifacts = list(
        session.scalars(
            select(DocumentArtifact)
            .where(DocumentArtifact.version_id == version.id)
            .order_by(DocumentArtifact.created_at)
        )
    )
    return VersionRead(
        id=version.id,
        version_no=version.version_no,
        status=version.status,
        content_sha256=version.content_sha256,
        content_length=version.content_length,
        retrieved_at=version.retrieved_at,
        published_at=version.published_at,
        published_at_source=version.published_at_source,
        page_count=version.page_count,
        ocr_page_count=version.ocr_page_count,
        is_current=version.is_current,
        document_id=version.document_id,
        source_url=version.source_url,
        final_url=version.final_url,
        http_status=version.http_status,
        http_etag=version.http_etag,
        http_last_modified=version.http_last_modified,
        content_type=version.content_type,
        extraction_error_code=version.extraction_error_code,
        extraction_error_detail=version.extraction_error_detail,
        pdf_metadata=version.pdf_metadata or {},
        pipeline_version=version.pipeline_version,
        latest_extraction_run_id=version.latest_extraction_run_id,
        supersedes_version_id=version.supersedes_version_id,
        artifacts=[ArtifactRead.model_validate(artifact) for artifact in artifacts],
    )


def _versions_for(session: Session, document_id: uuid.UUID) -> list[DocumentVersion]:
    return list(
        session.scalars(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == document_id)
            .order_by(DocumentVersion.version_no.desc())
        )
    )


def build_document_read(session: Session, document: Document) -> DocumentRead:
    versions = _versions_for(session, document.id)
    current = next((version for version in versions if version.is_current), None)
    scheme_key = (
        session.scalar(select(Scheme.scheme_key).where(Scheme.id == document.scheme_id))
        if document.scheme_id
        else None
    )
    return DocumentRead(
        id=document.id,
        source_id=document.source_id,
        scheme_id=document.scheme_id,
        scheme_key=scheme_key,
        slug=document.slug,
        title=document.title,
        title_source=document.title_source,
        canonical_url=document.canonical_url,
        doc_type=document.doc_type,
        is_fictional=document.is_fictional,
        created_at=document.created_at,
        updated_at=document.updated_at,
        version_count=len(versions),
        current_version=_version_summary(current) if current else None,
    )


def build_document_detail(session: Session, document: Document) -> DocumentDetail:
    base = build_document_read(session, document)
    versions = _versions_for(session, document.id)
    return DocumentDetail(
        **base.model_dump(),
        versions=[_version_summary(version) for version in versions],
    )


def build_version_detail(session: Session, version: DocumentVersion) -> VersionDetail:
    base = build_version_read(session, version)
    runs = list(
        session.scalars(
            select(ExtractionRun)
            .where(ExtractionRun.version_id == version.id)
            .order_by(ExtractionRun.started_at.desc())
        )
    )
    return VersionDetail(
        **base.model_dump(),
        extraction_runs=[ExtractionRunRead.model_validate(run) for run in runs],
    )


def get_document_or_404(session: Session, document_id: uuid.UUID) -> Document:
    document = session.get(Document, document_id)
    if document is None:
        raise IngestionError(404, "document_not_found", "No document exists with that id.")
    return document


def get_version_or_404(session: Session, version_id: uuid.UUID) -> DocumentVersion:
    version = session.get(DocumentVersion, version_id)
    if version is None:
        raise IngestionError(404, "version_not_found", "No version exists with that id.")
    return version


def get_page(
    session: Session,
    version_id: uuid.UUID,
    page_no: int,
    extraction_run_id: uuid.UUID | None = None,
) -> PageRead:
    version = get_version_or_404(session, version_id)
    run_id = extraction_run_id or version.latest_extraction_run_id
    if run_id is None:
        raise IngestionError(
            404, "no_extraction_output", "This version has no successful extraction output."
        )
    page = session.scalars(
        select(DocumentPage).where(
            DocumentPage.extraction_run_id == run_id, DocumentPage.page_no == page_no
        )
    ).first()
    if page is None:
        raise IngestionError(404, "page_not_found", "No page exists at that number.")
    return PageRead.model_validate(page)


def list_documents(
    session: Session,
    *,
    source_id: uuid.UUID | None = None,
    doc_type: str | None = None,
    scheme_key: str | None = None,
    q: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[Document], int, dict[uuid.UUID, list[DocumentVersion]]]:
    stmt = select(Document)
    count_stmt = select(func.count(func.distinct(Document.id)))

    if scheme_key is not None:
        stmt = stmt.join(Scheme, Scheme.id == Document.scheme_id).where(
            Scheme.scheme_key == scheme_key
        )
        count_stmt = count_stmt.join(Scheme, Scheme.id == Document.scheme_id).where(
            Scheme.scheme_key == scheme_key
        )
    if source_id is not None:
        stmt = stmt.where(Document.source_id == source_id)
        count_stmt = count_stmt.where(Document.source_id == source_id)
    if doc_type is not None:
        stmt = stmt.where(Document.doc_type == doc_type)
        count_stmt = count_stmt.where(Document.doc_type == doc_type)
    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(Document.title.ilike(pattern) | Document.canonical_url.ilike(pattern))
        count_stmt = count_stmt.where(
            Document.title.ilike(pattern) | Document.canonical_url.ilike(pattern)
        )

    total = int(session.scalar(count_stmt) or 0)
    documents = list(
        session.scalars(
            stmt.order_by(Document.created_at.desc(), Document.id).limit(limit).offset(offset)
        )
    )
    versions_by_document = {
        document.id: _versions_for(session, document.id) for document in documents
    }
    return documents, total, versions_by_document


def build_document_list(
    session: Session,
    documents: list[Document],
    versions_by_document: dict[uuid.UUID, list[DocumentVersion]],
    *,
    total: int,
    limit: int,
    offset: int,
) -> DocumentListResponse:
    items: list[DocumentRead] = []
    for document in documents:
        versions = versions_by_document.get(document.id, [])
        current = next((version for version in versions if version.is_current), None)
        scheme_key = (
            session.scalar(select(Scheme.scheme_key).where(Scheme.id == document.scheme_id))
            if document.scheme_id
            else None
        )
        items.append(
            DocumentRead(
                id=document.id,
                source_id=document.source_id,
                scheme_id=document.scheme_id,
                scheme_key=scheme_key,
                slug=document.slug,
                title=document.title,
                title_source=document.title_source,
                canonical_url=document.canonical_url,
                doc_type=document.doc_type,
                is_fictional=document.is_fictional,
                created_at=document.created_at,
                updated_at=document.updated_at,
                version_count=len(versions),
                current_version=_version_summary(current) if current else None,
            )
        )
    return DocumentListResponse(items=items, total=total, limit=limit, offset=offset)


def list_attempts(
    session: Session,
    *,
    source_id: uuid.UUID | None = None,
    document_id: uuid.UUID | None = None,
    outcome: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[IngestionAttempt], int]:
    stmt = select(IngestionAttempt)
    count_stmt = select(func.count()).select_from(IngestionAttempt)
    if source_id is not None:
        stmt = stmt.where(IngestionAttempt.source_id == source_id)
        count_stmt = count_stmt.where(IngestionAttempt.source_id == source_id)
    if document_id is not None:
        stmt = stmt.where(IngestionAttempt.document_id == document_id)
        count_stmt = count_stmt.where(IngestionAttempt.document_id == document_id)
    if outcome is not None:
        stmt = stmt.where(IngestionAttempt.outcome == outcome)
        count_stmt = count_stmt.where(IngestionAttempt.outcome == outcome)

    total = int(session.scalar(count_stmt) or 0)
    attempts = list(
        session.scalars(
            stmt.order_by(IngestionAttempt.started_at.desc()).limit(limit).offset(offset)
        )
    )
    return attempts, total
