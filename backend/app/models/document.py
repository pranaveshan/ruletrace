"""Documents, immutable versions and stored artifacts.

A ``document`` is the stable identity of a publication at a URL on an approved
source. A ``document_version`` is one observed content state and is append-only:
its content hash, URL, retrieval time and artifact are never rewritten. Re-running
extraction adds an ``extraction_run`` rather than touching the version's history.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import JSON

from app.models.base import Base, TimestampMixin

DOC_TYPES = (
    "notification",
    "guideline",
    "corrigendum",
    "amendment",
    "faq",
    "form",
    "circular",
    "order",
    "other",
)
TITLE_SOURCES = ("operator", "pdf_metadata", "url")
VERSION_STATUSES = ("pending", "extracted", "ocr_required", "extraction_failed")
PUBLISHED_AT_SOURCES = ("operator", "unknown")

_METADATA_TYPE = JSONB(astext_type=Text()).with_variant(JSON(), "sqlite")


class Document(TimestampMixin, Base):
    __tablename__ = "document"
    __table_args__ = (
        UniqueConstraint("source_id", "canonical_url", name="uq_document_source_url"),
        UniqueConstraint("source_id", "slug", name="uq_document_source_slug"),
        CheckConstraint(f"doc_type IN {DOC_TYPES}", name="doc_type_allowed"),
        CheckConstraint(f"title_source IN {TITLE_SOURCES}", name="title_source_allowed"),
        Index("ix_document_source_created", "source_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("source.id", ondelete="CASCADE"), nullable=False
    )
    scheme_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("scheme.id", ondelete="SET NULL")
    )
    slug: Mapped[str] = mapped_column(String(160), nullable=False)
    canonical_url: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    title_source: Mapped[str] = mapped_column(String(20), nullable=False, default="url")
    doc_type: Mapped[str] = mapped_column(String(30), nullable=False, default="notification")
    is_fictional: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class DocumentVersion(TimestampMixin, Base):
    __tablename__ = "document_version"
    __table_args__ = (
        UniqueConstraint("document_id", "version_no", name="uq_document_version_number"),
        UniqueConstraint("document_id", "content_sha256", name="uq_document_version_content"),
        CheckConstraint(f"status IN {VERSION_STATUSES}", name="status_allowed"),
        CheckConstraint(
            f"published_at_source IN {PUBLISHED_AT_SOURCES}",
            name="published_at_source_allowed",
        ),
        Index("ix_document_version_document", "document_id", "version_no"),
        Index("ix_document_version_sha256", "content_sha256"),
        Index(
            "uq_document_version_current",
            "document_id",
            unique=True,
            postgresql_where=text("is_current"),
            sqlite_where=text("is_current = 1"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document.id", ondelete="CASCADE"), nullable=False
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    final_url: Mapped[str] = mapped_column(Text, nullable=False)
    http_status: Mapped[int] = mapped_column(Integer, nullable=False)
    http_etag: Mapped[str | None] = mapped_column(String(200))
    http_last_modified: Mapped[str | None] = mapped_column(String(100))
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    content_length: Mapped[int] = mapped_column(BigInteger, nullable=False)
    published_at: Mapped[date | None] = mapped_column(Date)
    published_at_source: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ocr_page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    extraction_error_code: Mapped[str | None] = mapped_column(String(50))
    extraction_error_detail: Mapped[str | None] = mapped_column(Text)
    pdf_metadata: Mapped[dict[str, Any]] = mapped_column(
        _METADATA_TYPE, nullable=False, default=dict
    )
    pipeline_version: Mapped[str] = mapped_column(String(40), nullable=False)
    latest_extraction_run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True))
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    supersedes_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document_version.id", ondelete="SET NULL")
    )


class DocumentArtifact(Base):
    __tablename__ = "document_artifact"
    __table_args__ = (UniqueConstraint("version_id", "sha256", name="uq_document_artifact_hash"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("document_version.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="pdf")
    storage_key: Mapped[str] = mapped_column(String(200), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
