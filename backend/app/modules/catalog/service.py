"""Read-only queries over approved sources and verified rules.

Only documents whose source has been approved are visible, and only rules whose
verification status is ``verified`` are ever returned to an ordinary user.
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased, selectinload

from app.core.errors import RegistryError
from app.models.comparison import RuleChange, RuleChangeSet
from app.models.document import Document, DocumentVersion
from app.models.rule import Rule, RuleEvidence
from app.models.scheme import Scheme
from app.models.source import Source
from app.modules.catalog.schemas import (
    DocumentDetail,
    DocumentListResponse,
    DocumentSummary,
    EvidenceRead,
    RuleChangeListResponse,
    RuleChangeRead,
    RuleDetail,
    RuleListResponse,
    RuleSummary,
    SourceDetail,
    SourceListResponse,
    SourceSchemeRef,
    SourceSummary,
    VersionRead,
    VersionSummary,
)


def _approved_conditions() -> list:
    return [Source.approved_at.is_not(None)]


def list_sources(
    session: Session,
    *,
    q: str | None = None,
    trust_tier: str | None = None,
    jurisdiction_level: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> SourceListResponse:
    conditions = _approved_conditions()
    if q:
        pattern = f"%{q.strip()}%"
        conditions.append(
            Source.name.ilike(pattern)
            | Source.issuing_authority.ilike(pattern)
            | Source.slug.ilike(pattern)
        )
    if trust_tier is not None:
        conditions.append(Source.trust_tier == trust_tier)
    if jurisdiction_level is not None:
        conditions.append(Source.jurisdiction_level == jurisdiction_level)

    count_stmt = select(func.count()).select_from(Source)
    stmt = select(Source)
    for condition in conditions:
        count_stmt = count_stmt.where(condition)
        stmt = stmt.where(condition)
    total = int(session.scalar(count_stmt) or 0)
    items = list(session.scalars(stmt.order_by(Source.name, Source.id).limit(limit).offset(offset)))
    return SourceListResponse(
        items=[SourceSummary.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


def get_source_or_404(session: Session, source_id: uuid.UUID) -> Source:
    source = session.scalars(
        select(Source)
        .where(Source.id == source_id, *_approved_conditions())
        .options(selectinload(Source.schemes))
    ).first()
    if source is None:
        raise RegistryError(404, "source_not_found", "No approved source exists with that id.")
    return source


def build_source_detail(source: Source) -> SourceDetail:
    return SourceDetail.model_validate(source).model_copy(
        update={
            "schemes": [SourceSchemeRef.model_validate(scheme) for scheme in source.schemes],
        }
    )


def _visible_document_conditions() -> list:
    return [Source.approved_at.is_not(None)]


def list_documents(
    session: Session,
    *,
    q: str | None = None,
    scheme_key: str | None = None,
    doc_type: str | None = None,
    source_id: uuid.UUID | None = None,
    limit: int = 25,
    offset: int = 0,
) -> DocumentListResponse:
    conditions = _visible_document_conditions()
    if q:
        pattern = f"%{q.strip()}%"
        conditions.append(Document.title.ilike(pattern))
    if doc_type is not None:
        conditions.append(Document.doc_type == doc_type)
    if source_id is not None:
        conditions.append(Document.source_id == source_id)
    if scheme_key is not None:
        conditions.append(Scheme.scheme_key == scheme_key)

    base = (
        select(Document, Scheme.scheme_key, Source.id, Source.name, Source.base_url)
        .join(Source, Source.id == Document.source_id)
        .outerjoin(Scheme, Scheme.id == Document.scheme_id)
    )
    count_stmt = (
        select(func.count(func.distinct(Document.id)))
        .join(Source, Source.id == Document.source_id)
        .outerjoin(Scheme, Scheme.id == Document.scheme_id)
    )
    for condition in conditions:
        base = base.where(condition)
        count_stmt = count_stmt.where(condition)

    total = int(session.scalar(count_stmt) or 0)
    rows = session.execute(
        base.order_by(Document.created_at.desc(), Document.id).limit(limit).offset(offset)
    ).all()
    documents = [row[0] for row in rows]
    scheme_keys = {row[0].id: row[1] for row in rows}
    source_context = {row[0].id: (row[2], row[3], row[4]) for row in rows}
    if not documents:
        return DocumentListResponse(items=[], total=total, limit=limit, offset=offset)

    version_counts = dict(
        session.execute(
            select(DocumentVersion.document_id, func.count())
            .where(DocumentVersion.document_id.in_([item.id for item in documents]))
            .group_by(DocumentVersion.document_id)
        ).all()
    )
    current_versions = {
        version.document_id: version
        for version in session.scalars(
            select(DocumentVersion).where(
                DocumentVersion.document_id.in_([item.id for item in documents]),
                DocumentVersion.is_current.is_(True),
            )
        )
    }
    items = [
        _document_summary(
            document,
            scheme_keys.get(document.id),
            int(version_counts.get(document.id, 0)),
            current_versions.get(document.id),
            *source_context.get(document.id, (None, "", "")),
        )
        for document in documents
    ]
    return DocumentListResponse(items=items, total=total, limit=limit, offset=offset)


def _document_summary(
    document: Document,
    scheme_key: str | None,
    version_count: int,
    current_version: DocumentVersion | None,
    source_id: uuid.UUID | None,
    source_name: str,
    source_url: str,
) -> DocumentSummary:
    return DocumentSummary(
        id=document.id,
        title=document.title,
        doc_type=document.doc_type,
        scheme_key=scheme_key,
        canonical_url=document.canonical_url,
        is_fictional=document.is_fictional,
        version_count=version_count,
        source_id=source_id,
        source_name=source_name,
        source_url=source_url,
        current_version=VersionSummary.model_validate(current_version)
        if current_version is not None
        else None,
    )


def get_document_or_404(session: Session, document_id: uuid.UUID) -> Document:
    document = session.scalars(
        select(Document)
        .join(Source, Source.id == Document.source_id)
        .where(Document.id == document_id, *_visible_document_conditions())
    ).first()
    if document is None:
        raise RegistryError(404, "document_not_found", "No document exists with that id.")
    return document


def build_document_detail(session: Session, document: Document) -> DocumentDetail:
    schemes = {document.scheme_id} if document.scheme_id else set()
    scheme_key = (
        session.scalar(select(Scheme.scheme_key).where(Scheme.id == document.scheme_id))
        if schemes
        else None
    )
    versions = list(
        session.scalars(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == document.id)
            .order_by(DocumentVersion.version_no.desc())
        )
    )
    current = next((item for item in versions if item.is_current), None)
    source = session.get(Source, document.source_id)
    summary = _document_summary(
        document,
        scheme_key,
        len(versions),
        current,
        document.source_id,
        source.name if source is not None else "",
        source.base_url if source is not None else "",
    )
    return DocumentDetail(
        **summary.model_dump(),
        versions=[VersionSummary.model_validate(item) for item in versions],
    )


def list_versions(session: Session, document_id: uuid.UUID) -> list[VersionSummary]:
    document = get_document_or_404(session, document_id)
    versions = session.scalars(
        select(DocumentVersion)
        .where(DocumentVersion.document_id == document.id)
        .order_by(DocumentVersion.version_no.desc())
    )
    return [VersionSummary.model_validate(item) for item in versions]


def get_version_or_404(session: Session, version_id: uuid.UUID) -> DocumentVersion:
    version = session.scalars(
        select(DocumentVersion)
        .join(Document, Document.id == DocumentVersion.document_id)
        .join(Source, Source.id == Document.source_id)
        .where(DocumentVersion.id == version_id, *_visible_document_conditions())
    ).first()
    if version is None:
        raise RegistryError(404, "document_version_not_found", "No version exists with that id.")
    return version


def build_version_read(version: DocumentVersion) -> VersionRead:
    return VersionRead.model_validate(version)


def _visible_rule_conditions() -> list:
    return [
        Rule.verification_status == "verified",
        Source.approved_at.is_not(None),
    ]


def _rule_context(session: Session, rules: list[Rule]) -> dict[uuid.UUID, dict[str, object]]:
    if not rules:
        return {}
    rows = session.execute(
        select(
            Rule.id,
            Document.title,
            Document.canonical_url,
            Source.name,
            Source.base_url,
            DocumentVersion.version_no,
        )
        .join(Document, Document.id == Rule.document_id)
        .join(Source, Source.id == Document.source_id)
        .join(DocumentVersion, DocumentVersion.id == Rule.version_id)
        .where(Rule.id.in_([rule.id for rule in rules]))
    ).all()
    return {
        row[0]: {
            "document_title": row[1],
            "document_url": row[2],
            "source_name": row[3],
            "source_base_url": row[4],
            "version_no": row[5],
        }
        for row in rows
    }


def _rule_summaries(session: Session, rules: list[Rule]) -> list[RuleSummary]:
    context = _rule_context(session, rules)
    return [
        RuleSummary.model_validate(rule).model_copy(update=context.get(rule.id, {}))
        for rule in rules
    ]


def list_rules(
    session: Session,
    *,
    document_id: uuid.UUID | None = None,
    version_id: uuid.UUID | None = None,
    scheme_key: str | None = None,
    category: str | None = None,
    concept_key: str | None = None,
    q: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> RuleListResponse:
    conditions = _visible_rule_conditions()
    if document_id is not None:
        conditions.append(Rule.document_id == document_id)
    if version_id is not None:
        conditions.append(Rule.version_id == version_id)
    if scheme_key is not None:
        conditions.append(Scheme.scheme_key == scheme_key)
    if category is not None:
        conditions.append(Rule.category == category)
    if concept_key is not None:
        conditions.append(Rule.concept_key == concept_key)
    if q:
        pattern = f"%{q.strip()}%"
        conditions.append(Rule.concept_key.ilike(pattern) | Rule.subject.ilike(pattern))

    stmt = (
        select(Rule)
        .join(Document, Document.id == Rule.document_id)
        .join(Source, Source.id == Document.source_id)
        .outerjoin(Scheme, Scheme.id == Document.scheme_id)
    )
    count_stmt = (
        select(func.count(func.distinct(Rule.id)))
        .join(Document, Document.id == Rule.document_id)
        .join(Source, Source.id == Document.source_id)
        .outerjoin(Scheme, Scheme.id == Document.scheme_id)
    )
    for condition in conditions:
        stmt = stmt.where(condition)
        count_stmt = count_stmt.where(condition)
    total = int(session.scalar(count_stmt) or 0)
    rules = list(
        session.scalars(stmt.order_by(Rule.created_at.desc(), Rule.id).limit(limit).offset(offset))
    )
    return RuleListResponse(
        items=_rule_summaries(session, rules),
        total=total,
        limit=limit,
        offset=offset,
    )


def get_rule_or_404(session: Session, rule_id: uuid.UUID) -> Rule:
    rule = session.scalars(
        select(Rule)
        .join(Document, Document.id == Rule.document_id)
        .join(Source, Source.id == Document.source_id)
        .where(Rule.id == rule_id, *_visible_rule_conditions())
    ).first()
    if rule is None:
        raise RegistryError(404, "rule_not_found", "No verified rule exists with that id.")
    return rule


def evidence_for_rule(session: Session, rule_id: uuid.UUID) -> list[EvidenceRead]:
    rows = session.scalars(
        select(RuleEvidence)
        .where(RuleEvidence.rule_id == rule_id)
        .order_by(RuleEvidence.page_no, RuleEvidence.char_start)
    )
    return [EvidenceRead.model_validate(item) for item in rows]


def build_rule_detail(session: Session, rule: Rule) -> RuleDetail:
    context = _rule_context(session, [rule]).get(rule.id, {})
    return RuleDetail.model_validate(rule).model_copy(
        update={**context, "evidence": evidence_for_rule(session, rule.id)}
    )


def evidence_for_version(
    session: Session,
    version_id: uuid.UUID,
    *,
    rule_id: uuid.UUID | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[EvidenceRead]:
    get_version_or_404(session, version_id)
    rule_conditions = [Rule.version_id == version_id, *_visible_rule_conditions()]
    if rule_id is not None:
        rule_conditions.append(Rule.id == rule_id)
    rule_ids = list(
        session.scalars(
            select(Rule.id)
            .join(Document, Document.id == Rule.document_id)
            .join(Source, Source.id == Document.source_id)
            .where(*rule_conditions)
        )
    )
    if not rule_ids:
        if rule_id is not None:
            raise RegistryError(
                404, "rule_evidence_not_found", "No permitted evidence exists for that rule."
            )
        return []
    rows = session.scalars(
        select(RuleEvidence)
        .where(RuleEvidence.rule_id.in_(rule_ids))
        .order_by(RuleEvidence.page_no, RuleEvidence.char_start, RuleEvidence.id)
        .limit(limit)
        .offset(offset)
    )
    return [EvidenceRead.model_validate(item) for item in rows]


def _change_context(
    session: Session, changes: list[RuleChange]
) -> dict[uuid.UUID, dict[str, object]]:
    if not changes:
        return {}
    from_version = aliased(DocumentVersion)
    to_version = aliased(DocumentVersion)
    rows = session.execute(
        select(
            RuleChange.id,
            Document.id,
            Document.title,
            Document.canonical_url,
            Source.name,
            Source.base_url,
            from_version.version_no,
            to_version.version_no,
        )
        .join(RuleChangeSet, RuleChangeSet.id == RuleChange.change_set_id)
        .join(Document, Document.id == RuleChangeSet.document_id)
        .join(Source, Source.id == Document.source_id)
        .join(from_version, from_version.id == RuleChangeSet.from_version_id)
        .join(to_version, to_version.id == RuleChangeSet.to_version_id)
        .where(RuleChange.id.in_([change.id for change in changes]))
    ).all()
    return {
        row[0]: {
            "document_id": row[1],
            "document_title": row[2],
            "document_url": row[3],
            "source_name": row[4],
            "source_base_url": row[5],
            "from_version_no": row[6],
            "to_version_no": row[7],
        }
        for row in rows
    }


def _change_reads(session: Session, changes: list[RuleChange]) -> list[RuleChangeRead]:
    context = _change_context(session, changes)
    return [
        RuleChangeRead.model_validate(change).model_copy(update=context.get(change.id, {}))
        for change in changes
    ]


def get_change_or_404(session: Session, change_id: uuid.UUID) -> RuleChange:
    change = session.scalars(
        select(RuleChange)
        .join(RuleChangeSet, RuleChangeSet.id == RuleChange.change_set_id)
        .join(Document, Document.id == RuleChangeSet.document_id)
        .join(Source, Source.id == Document.source_id)
        .where(
            RuleChange.id == change_id,
            RuleChange.verification_status == "verified",
            RuleChangeSet.status == "reviewed",
            Source.approved_at.is_not(None),
        )
    ).first()
    if change is None:
        raise RegistryError(404, "rule_change_not_found", "No verified change exists with that id.")
    return change


def build_change_read(session: Session, change: RuleChange) -> RuleChangeRead:
    return _change_reads(session, [change])[0]


def list_rule_changes(
    session: Session,
    *,
    document_id: uuid.UUID | None = None,
    scheme_key: str | None = None,
    concept_key: str | None = None,
    direction: str | None = None,
    change_type: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> RuleChangeListResponse:
    conditions = [
        RuleChange.verification_status == "verified",
        RuleChangeSet.status == "reviewed",
        Source.approved_at.is_not(None),
    ]
    if document_id is not None:
        conditions.append(RuleChangeSet.document_id == document_id)
    if scheme_key is not None:
        conditions.append(RuleChangeSet.scheme_key == scheme_key)
    if concept_key is not None:
        conditions.append(RuleChange.concept_key == concept_key)
    if direction is not None:
        conditions.append(RuleChange.direction == direction)
    if change_type is not None:
        conditions.append(RuleChange.change_type == change_type)

    stmt = (
        select(RuleChange)
        .join(RuleChangeSet, RuleChangeSet.id == RuleChange.change_set_id)
        .join(Document, Document.id == RuleChangeSet.document_id)
        .join(Source, Source.id == Document.source_id)
    )
    count_stmt = (
        select(func.count(func.distinct(RuleChange.id)))
        .join(RuleChangeSet, RuleChangeSet.id == RuleChange.change_set_id)
        .join(Document, Document.id == RuleChangeSet.document_id)
        .join(Source, Source.id == Document.source_id)
    )
    for condition in conditions:
        stmt = stmt.where(condition)
        count_stmt = count_stmt.where(condition)
    total = int(session.scalar(count_stmt) or 0)
    changes = list(
        session.scalars(
            stmt.order_by(RuleChange.created_at.desc(), RuleChange.id).limit(limit).offset(offset)
        )
    )
    return RuleChangeListResponse(
        items=_change_reads(session, changes),
        total=total,
        limit=limit,
        offset=offset,
    )
