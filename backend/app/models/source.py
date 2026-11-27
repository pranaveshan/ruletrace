"""Official source registry.

Only domains listed on an approved source may be fetched by ingestion. Approval
is an explicit administrator action recorded with an actor reference and a time;
the database itself refuses to mark a source enabled without that approval and a
documented robots/terms review.

``allowed_domains`` and ``allowed_content_types`` are PostgreSQL arrays in
production and JSON arrays on SQLite, which is used only for the test suite.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    Text,
    Uuid,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.scheme import Scheme

TRUST_TIERS = ("T1", "T2", "T3")
JURISDICTION_LEVELS = ("central", "state", "ut", "institution")
DISCOVERY_MODES = ("listing_page", "sitemap", "manual_url", "feed")
SOURCE_TYPES = (
    "notification_portal",
    "scholarship_portal",
    "department_website",
    "gazette",
    "institution_website",
    "other",
)
MONITORING_STATUSES = ("enabled", "disabled", "review_required")

_ALLOWED_DOMAINS_TYPE = ARRAY(Text()).with_variant(JSON(), "sqlite")
_LISTING_TYPE = JSONB(astext_type=Text()).with_variant(JSON(), "sqlite")
_CONTENT_TYPES_TYPE = ARRAY(Text()).with_variant(JSON(), "sqlite")


class Source(TimestampMixin, Base):
    __tablename__ = "source"
    __table_args__ = (
        CheckConstraint(f"trust_tier IN {TRUST_TIERS}", name="trust_tier_allowed"),
        CheckConstraint(
            f"jurisdiction_level IN {JURISDICTION_LEVELS}",
            name="jurisdiction_level_allowed",
        ),
        CheckConstraint(f"discovery_mode IN {DISCOVERY_MODES}", name="discovery_mode_allowed"),
        CheckConstraint(f"source_type IN {SOURCE_TYPES}", name="source_type_allowed"),
        CheckConstraint(
            f"monitoring_status IN {MONITORING_STATUSES}",
            name="monitoring_status_allowed",
        ),
        CheckConstraint(
            "monitoring_interval_minutes BETWEEN 30 AND 10080",
            name="monitoring_interval_range",
        ),
        CheckConstraint(
            "last_observed_document_sha256 IS NULL OR length(last_observed_document_sha256) = 64",
            name="document_hash_length",
        ),
        CheckConstraint(
            "monitoring_status <> 'enabled' OR ("
            "approved_at IS NOT NULL "
            "AND robots_policy_reviewed_at IS NOT NULL "
            "AND terms_review_notes IS NOT NULL "
            "AND length(trim(terms_review_notes)) > 0)",
            name="enabled_requires_approval",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    issuing_authority: Mapped[str] = mapped_column(String(300), nullable=False)
    jurisdiction_level: Mapped[str] = mapped_column(String(20), nullable=False)
    state_code: Mapped[str | None] = mapped_column(String(8))
    trust_tier: Mapped[str] = mapped_column(String(2), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="other")
    base_url: Mapped[str] = mapped_column(Text, nullable=False)
    allowed_domains: Mapped[list[str]] = mapped_column(_ALLOWED_DOMAINS_TYPE, nullable=False)
    discovery_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    listing_urls: Mapped[dict[str, Any]] = mapped_column(
        _LISTING_TYPE, nullable=False, default=dict
    )
    monitoring_interval_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=720)
    max_concurrency: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    allowed_content_types: Mapped[list[str]] = mapped_column(
        _CONTENT_TYPES_TYPE,
        nullable=False,
        default=lambda: ["application/pdf", "text/html"],
    )
    monitoring_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="review_required"
    )
    robots_policy_reviewed_at: Mapped[date | None] = mapped_column(Date)
    terms_review_notes: Mapped[str | None] = mapped_column(Text)
    approved_by_ref: Mapped[str | None] = mapped_column(String(120))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_successful_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_observed_document_sha256: Mapped[str | None] = mapped_column(String(64))
    is_fictional: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("app_user.id", ondelete="SET NULL")
    )

    schemes: Mapped[list[Scheme]] = relationship(
        secondary="source_scheme",
        lazy="selectin",
        order_by="Scheme.name",
    )
