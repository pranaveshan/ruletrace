"""Notification creation and per-user mailbox operations.

Notifications carry only document titles and identifiers; they never contain rule
values or an assessment outcome.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import RegistryError
from app.models.comparison import RuleChange, RuleChangeSet
from app.models.document import Document
from app.models.portal import Notification, SavedScheme
from app.models.scheme import Scheme
from app.models.source import Source


def _now() -> datetime:
    return datetime.now(UTC)


def _scheme_id_for(session: Session, change_set: RuleChangeSet) -> uuid.UUID | None:
    if change_set.scheme_key:
        scheme_id = session.scalar(
            select(Scheme.id).where(Scheme.scheme_key == change_set.scheme_key)
        )
        if scheme_id is not None:
            return scheme_id
    document = session.get(Document, change_set.document_id)
    return document.scheme_id if document is not None else None


def notify_change_set_reviewed(session: Session, change_set: RuleChangeSet) -> int:
    """Notify every user who saved the affected scheme. Idempotent per change set.

    Only published sets with at least one verified, substantive change are
    announced. The deep link targets a change id, which is what the public
    comparison route accepts; an all-rejected or editorial-only set produces no
    notification.
    """
    scheme_id = _scheme_id_for(session, change_set)
    if scheme_id is None:
        return 0
    document = session.get(Document, change_set.document_id)
    if document is None:
        return 0
    source = session.get(Source, document.source_id)
    if source is None or source.approved_at is None:
        return 0
    published_changes = list(
        session.scalars(
            select(RuleChange)
            .where(
                RuleChange.change_set_id == change_set.id,
                RuleChange.verification_status == "verified",
                RuleChange.substantive.is_(True),
                RuleChange.change_type != "editorial_change",
            )
            .order_by(RuleChange.created_at, RuleChange.id)
        )
    )
    if not published_changes:
        return 0
    title = document.title
    target_change = published_changes[0]
    user_ids = list(
        session.scalars(select(SavedScheme.user_id).where(SavedScheme.scheme_id == scheme_id))
    )
    dedupe_key = f"change_set:{change_set.id}:reviewed"
    created = 0
    for user_id in user_ids:
        existing = session.scalar(
            select(Notification.id).where(
                Notification.user_id == user_id, Notification.dedupe_key == dedupe_key
            )
        )
        if existing is not None:
            continue
        session.add(
            Notification(
                user_id=user_id,
                kind="rule_change_reviewed",
                title=f"Rule change reviewed: {title}",
                body=(
                    "A rule change for a scheme you saved has been reviewed. Read the verified "
                    "change and the official evidence before relying on it."
                ),
                link=f"/changes/{target_change.id}",
                dedupe_key=dedupe_key,
            )
        )
        created += 1
    session.flush()
    return created


def list_notifications(
    session: Session,
    user_id: uuid.UUID,
    *,
    unread_only: bool = False,
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[Notification], int, int]:
    conditions = [Notification.user_id == user_id]
    if unread_only:
        conditions.append(Notification.read_at.is_(None))
    total = int(
        session.scalar(select(func.count()).select_from(Notification).where(*conditions)) or 0
    )
    unread_count = int(
        session.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == user_id, Notification.read_at.is_(None))
        )
        or 0
    )
    items = list(
        session.scalars(
            select(Notification)
            .where(*conditions)
            .order_by(Notification.created_at.desc(), Notification.id)
            .limit(limit)
            .offset(offset)
        )
    )
    return items, total, unread_count


def mark_read(session: Session, user_id: uuid.UUID, notification_id: uuid.UUID) -> Notification:
    notification = session.get(Notification, notification_id)
    if notification is None or notification.user_id != user_id:
        raise RegistryError(404, "notification_not_found", "No notification exists with that id.")
    if notification.read_at is None:
        notification.read_at = _now()
        session.commit()
    return notification


def mark_all_read(session: Session, user_id: uuid.UUID) -> int:
    items = list(
        session.scalars(
            select(Notification).where(
                Notification.user_id == user_id, Notification.read_at.is_(None)
            )
        )
    )
    now = _now()
    for item in items:
        item.read_at = now
    if items:
        session.commit()
    return len(items)
