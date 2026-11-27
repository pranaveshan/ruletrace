"""Documents, immutable versions, extraction runs and ingestion attempts.

Revision ID: 0003_document_ingestion
Revises: 0002_source_registry
Create Date: 2026-11-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_document_ingestion"
down_revision: str | None = "0002_source_registry"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DOC_TYPES = (
    "'notification', 'guideline', 'corrigendum', 'amendment', 'faq', "
    "'form', 'circular', 'order', 'other'"
)


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "document",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scheme_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("slug", sa.String(length=160), nullable=False),
        sa.Column("canonical_url", sa.Text(), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("title_source", sa.String(length=20), nullable=False),
        sa.Column("doc_type", sa.String(length=30), nullable=False),
        sa.Column("is_fictional", sa.Boolean(), nullable=False, server_default=sa.false()),
        *_timestamps(),
        sa.CheckConstraint(f"doc_type IN ({DOC_TYPES})", name="doc_type_allowed"),
        sa.CheckConstraint(
            "title_source IN ('operator', 'pdf_metadata', 'url')", name="title_source_allowed"
        ),
        sa.ForeignKeyConstraint(
            ["source_id"], ["source.id"], name="fk_document_source_id_source", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["scheme_id"], ["scheme.id"], name="fk_document_scheme_id_scheme", ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_document"),
        sa.UniqueConstraint("source_id", "canonical_url", name="uq_document_source_url"),
        sa.UniqueConstraint("source_id", "slug", name="uq_document_source_slug"),
    )
    op.create_index("ix_document_source_created", "document", ["source_id", "created_at"])

    op.create_table(
        "document_version",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("final_url", sa.Text(), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=False),
        sa.Column("http_etag", sa.String(length=200), nullable=True),
        sa.Column("http_last_modified", sa.String(length=100), nullable=True),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("content_length", sa.BigInteger(), nullable=False),
        sa.Column("published_at", sa.Date(), nullable=True),
        sa.Column(
            "published_at_source",
            sa.String(length=20),
            nullable=False,
            server_default="unknown",
        ),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("page_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ocr_page_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("extraction_error_code", sa.String(length=50), nullable=True),
        sa.Column("extraction_error_detail", sa.Text(), nullable=True),
        sa.Column(
            "pdf_metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("pipeline_version", sa.String(length=40), nullable=False),
        sa.Column("latest_extraction_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("is_current", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("supersedes_version_id", postgresql.UUID(as_uuid=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "status IN ('pending', 'extracted', 'ocr_required', 'extraction_failed')",
            name="status_allowed",
        ),
        sa.CheckConstraint(
            "published_at_source IN ('operator', 'unknown')",
            name="published_at_source_allowed",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["document.id"],
            name="fk_document_version_document_id_document",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["supersedes_version_id"],
            ["document_version.id"],
            name="fk_document_version_supersedes",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_document_version"),
        sa.UniqueConstraint("document_id", "version_no", name="uq_document_version_number"),
        sa.UniqueConstraint("document_id", "content_sha256", name="uq_document_version_content"),
    )
    op.create_index(
        "ix_document_version_document", "document_version", ["document_id", "version_no"]
    )
    op.create_index("ix_document_version_sha256", "document_version", ["content_sha256"])
    op.create_index(
        "uq_document_version_current",
        "document_version",
        ["document_id"],
        unique=True,
        postgresql_where=sa.text("is_current"),
    )

    op.create_table(
        "document_artifact",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False, server_default="pdf"),
        sa.Column("storage_key", sa.String(length=200), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["document_version.id"],
            name="fk_document_artifact_version_id_document_version",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_document_artifact"),
        sa.UniqueConstraint("version_id", "sha256", name="uq_document_artifact_hash"),
    )

    op.create_table(
        "extraction_run",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("pipeline_version", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("page_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ocr_page_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_code", sa.String(length=50), nullable=True),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("status IN ('succeeded', 'failed')", name="status_allowed"),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["document_version.id"],
            name="fk_extraction_run_version_id_document_version",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_extraction_run"),
    )
    op.create_index("ix_extraction_run_version", "extraction_run", ["version_id", "started_at"])

    op.create_table(
        "document_page",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("extraction_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("page_no", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("char_count", sa.Integer(), nullable=False),
        sa.Column("is_scanned", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "extraction_method",
            sa.String(length=20),
            nullable=False,
            server_default="pdf_text",
        ),
        sa.ForeignKeyConstraint(
            ["extraction_run_id"],
            ["extraction_run.id"],
            name="fk_document_page_run_id_extraction_run",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["document_version.id"],
            name="fk_document_page_version_id_document_version",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_document_page"),
        sa.UniqueConstraint("extraction_run_id", "page_no", name="uq_document_page_number"),
    )

    op.create_table(
        "ingestion_attempt",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("version_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("requested_url", sa.Text(), nullable=False),
        sa.Column("final_url", sa.Text(), nullable=True),
        sa.Column("outcome", sa.String(length=30), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("bytes_received", sa.BigInteger(), nullable=True),
        sa.Column("content_type", sa.String(length=100), nullable=True),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("error_code", sa.String(length=50), nullable=True),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "outcome IN ('created', 'duplicate', 'rejected', 'fetch_failed', "
            "'extraction_failed', 'storage_error')",
            name="outcome_allowed",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"], ["source.id"], name="fk_ingestion_attempt_source_id_source", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["document.id"],
            name="fk_ingestion_attempt_document_id_document",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["document_version.id"],
            name="fk_ingestion_attempt_version_id_document_version",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_ingestion_attempt"),
    )
    op.create_index(
        "ix_ingestion_attempt_source", "ingestion_attempt", ["source_id", "started_at"]
    )
    op.create_index("ix_ingestion_attempt_sha256", "ingestion_attempt", ["sha256"])


def downgrade() -> None:
    op.drop_index("ix_ingestion_attempt_sha256", table_name="ingestion_attempt")
    op.drop_index("ix_ingestion_attempt_source", table_name="ingestion_attempt")
    op.drop_table("ingestion_attempt")

    op.drop_table("document_page")

    op.drop_index("ix_extraction_run_version", table_name="extraction_run")
    op.drop_table("extraction_run")

    op.drop_table("document_artifact")

    op.drop_index("uq_document_version_current", table_name="document_version")
    op.drop_index("ix_document_version_sha256", table_name="document_version")
    op.drop_index("ix_document_version_document", table_name="document_version")
    op.drop_table("document_version")

    op.drop_index("ix_document_source_created", table_name="document")
    op.drop_table("document")
