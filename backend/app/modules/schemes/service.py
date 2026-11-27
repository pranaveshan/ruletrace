"""Scheme directory queries and saved-scheme bookmarks."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import RegistryError
from app.models.associations import source_scheme
from app.models.document import Document
from app.models.portal import SavedScheme
from app.models.scheme import Scheme
from app.models.source import Source
from app.modules.schemes.schemas import (
    SavedSchemeRead,
    SchemeDetail,
    SchemeListResponse,
    SchemeSourceRef,
    SchemeSummary,
)


def get_scheme_or_404(session: Session, scheme_id: uuid.UUID) -> Scheme:
    scheme = session.get(Scheme, scheme_id)
    if scheme is None:
        raise RegistryError(404, "scheme_not_found", "No scheme exists with that id.")
    return scheme


def _saved_ids(session: Session, user_id: uuid.UUID, scheme_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    if not scheme_ids:
        return set()
    return set(
        session.scalars(
            select(SavedScheme.scheme_id).where(
                SavedScheme.user_id == user_id, SavedScheme.scheme_id.in_(scheme_ids)
            )
        )
    )


def list_schemes(
    session: Session,
    user_id: uuid.UUID,
    *,
    q: str | None = None,
    level: str | None = None,
    state_code: str | None = None,
    status: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> SchemeListResponse:
    conditions = []
    if q:
        pattern = f"%{q.strip()}%"
        conditions.append(
            Scheme.name.ilike(pattern)
            | Scheme.scheme_key.ilike(pattern)
            | Scheme.administering_body.ilike(pattern)
        )
    if level is not None:
        conditions.append(Scheme.level == level)
    if state_code is not None:
        conditions.append(Scheme.state_code == state_code.upper())
    if status is not None:
        conditions.append(Scheme.status == status)

    stmt = select(Scheme)
    count_stmt = select(func.count()).select_from(Scheme)
    for condition in conditions:
        stmt = stmt.where(condition)
        count_stmt = count_stmt.where(condition)
    total = int(session.scalar(count_stmt) or 0)
    schemes = list(
        session.scalars(stmt.order_by(Scheme.name, Scheme.id).limit(limit).offset(offset))
    )
    saved = _saved_ids(session, user_id, [scheme.id for scheme in schemes])
    return SchemeListResponse(
        items=[
            SchemeSummary.model_validate(scheme).model_copy(update={"saved": scheme.id in saved})
            for scheme in schemes
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


def build_detail(session: Session, scheme: Scheme, user_id: uuid.UUID) -> SchemeDetail:
    source_count = int(
        session.scalar(
            select(func.count())
            .select_from(source_scheme)
            .join(Source, Source.id == source_scheme.c.source_id)
            .where(
                source_scheme.c.scheme_id == scheme.id,
                Source.approved_at.is_not(None),
            )
        )
        or 0
    )
    document_count = int(
        session.scalar(
            select(func.count())
            .select_from(Document)
            .join(Source, Source.id == Document.source_id)
            .where(
                Document.scheme_id == scheme.id,
                Source.approved_at.is_not(None),
            )
        )
        or 0
    )
    saved = bool(_saved_ids(session, user_id, [scheme.id]))
    sources = list(
        session.scalars(
            select(Source)
            .join(source_scheme, source_scheme.c.source_id == Source.id)
            .where(
                source_scheme.c.scheme_id == scheme.id,
                Source.approved_at.is_not(None),
            )
            .order_by(Source.name)
        )
    )
    return SchemeDetail.model_validate(scheme).model_copy(
        update={
            "saved": saved,
            "source_count": source_count,
            "document_count": document_count,
            "sources": [SchemeSourceRef.model_validate(source) for source in sources],
        }
    )


def save_scheme(
    session: Session, user_id: uuid.UUID, scheme_id: uuid.UUID
) -> tuple[SavedScheme, bool]:
    get_scheme_or_404(session, scheme_id)
    existing = session.scalar(
        select(SavedScheme).where(
            SavedScheme.user_id == user_id, SavedScheme.scheme_id == scheme_id
        )
    )
    if existing is not None:
        return existing, False
    saved = SavedScheme(user_id=user_id, scheme_id=scheme_id)
    session.add(saved)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        existing = session.scalar(
            select(SavedScheme).where(
                SavedScheme.user_id == user_id, SavedScheme.scheme_id == scheme_id
            )
        )
        if existing is None:
            raise
        return existing, False
    session.commit()
    return saved, True


def unsave_scheme(session: Session, user_id: uuid.UUID, scheme_id: uuid.UUID) -> None:
    get_scheme_or_404(session, scheme_id)
    saved = session.scalar(
        select(SavedScheme).where(
            SavedScheme.user_id == user_id, SavedScheme.scheme_id == scheme_id
        )
    )
    if saved is not None:
        session.delete(saved)
        session.commit()


def list_saved_schemes(session: Session, user_id: uuid.UUID) -> list[SavedSchemeRead]:
    rows = session.execute(
        select(SavedScheme, Scheme)
        .join(Scheme, Scheme.id == SavedScheme.scheme_id)
        .where(SavedScheme.user_id == user_id)
        .order_by(SavedScheme.created_at.desc())
    ).all()
    return [
        SavedSchemeRead(
            id=saved.id,
            scheme_id=scheme.id,
            scheme_key=scheme.scheme_key,
            name=scheme.name,
            created_at=saved.created_at,
        )
        for saved, scheme in rows
    ]
