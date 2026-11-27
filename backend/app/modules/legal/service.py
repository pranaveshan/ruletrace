"""Legal acceptance, data export and account deletion.

Deletion is a real removal of the account and the data derived from it. The
hash-chained audit log is retained: it contains a pseudonymous actor reference
(``user:<uuid>``), a role and a reason, never the email address or password.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.errors import RegistryError
from app.core.security import UserPrincipal
from app.models.impact import ApplicantProfile, ImpactAssessment, ImpactFactor, SavedScholarship
from app.models.legal import LegalAcceptance
from app.models.portal import Notification, SavedScheme, UserSession
from app.models.scheme import Scheme
from app.models.user import AppUser
from app.modules.audit.service import record_event
from app.modules.auth.schemas import RegisterRequest
from app.modules.auth.service import verify_password
from app.modules.legal.documents import ACCEPTABLE_DOCUMENTS, current_versions
from app.modules.legal.schemas import AcceptanceRequest, DeletionRequest


def _owner_ref(user_id: uuid.UUID) -> str:
    return f"user:{user_id}"


def assert_current_versions(terms_version: str, privacy_version: str) -> None:
    expected = current_versions()
    if (
        terms_version != expected["terms_of_service"]
        or privacy_version != expected["privacy_policy"]
    ):
        raise RegistryError(
            409,
            "legal_documents_changed",
            "The Terms of Service or Privacy Policy has changed. "
            "Reload the page and accept the current documents.",
        )


def _acceptance_rows(session: Session, user_id: uuid.UUID) -> list[LegalAcceptance]:
    return list(
        session.scalars(
            select(LegalAcceptance)
            .where(LegalAcceptance.user_id == user_id)
            .order_by(LegalAcceptance.accepted_at, LegalAcceptance.id)
        )
    )


def record_acceptance(
    session: Session,
    user: AppUser,
    *,
    terms_version: str,
    privacy_version: str,
    source: str,
    actor_type: str,
    actor_ref: str,
) -> list[LegalAcceptance]:
    """Add acceptance rows for the current versions. Re-accepting is idempotent."""
    versions = {
        "terms_of_service": terms_version,
        "privacy_policy": privacy_version,
    }
    created: list[LegalAcceptance] = []
    for document, version in versions.items():
        if document not in ACCEPTABLE_DOCUMENTS:
            continue
        existing = session.scalar(
            select(LegalAcceptance).where(
                LegalAcceptance.user_id == user.id,
                LegalAcceptance.document == document,
                LegalAcceptance.document_version == version,
            )
        )
        if existing is not None:
            continue
        row = LegalAcceptance(
            user_id=user.id,
            document=document,
            document_version=version,
            source=source,
            accepted_at=datetime.now(UTC),
        )
        session.add(row)
        created.append(row)
    session.flush()
    if created:
        record_event(
            session,
            actor_type=actor_type,
            actor_ref=actor_ref,
            action="legal.accepted",
            target_type="app_user",
            target_id=user.id,
            changes={
                "documents": versions,
                "source": source,
            },
            reason="Legal documents accepted by the account holder.",
        )
    return created


def acceptance_status(
    session: Session, user_id: uuid.UUID
) -> tuple[bool, list[LegalAcceptance], list[str]]:
    expected = current_versions()
    rows = _acceptance_rows(session, user_id)
    latest: dict[str, LegalAcceptance] = {}
    for row in rows:
        latest[row.document] = row
    missing = [
        document
        for document, version in expected.items()
        if document not in latest or latest[document].document_version != version
    ]
    return (not missing, rows, missing)


def accept_current(
    session: Session, principal: UserPrincipal, payload: AcceptanceRequest
) -> tuple[bool, list[LegalAcceptance], list[str]]:
    user = session.get(AppUser, principal.user_id)
    if user is None:
        raise RegistryError(404, "user_not_found", "No user exists with that id.")
    assert_current_versions(payload.terms_of_service_version, payload.privacy_policy_version)
    record_acceptance(
        session,
        user,
        terms_version=payload.terms_of_service_version,
        privacy_version=payload.privacy_policy_version,
        source="reacceptance",
        actor_type="user",
        actor_ref=principal.actor_ref,
    )
    session.commit()
    up_to_date, rows, missing = acceptance_status(session, user.id)
    return up_to_date, rows, missing


def export_user_data(session: Session, principal: UserPrincipal) -> dict:
    user = session.get(AppUser, principal.user_id)
    if user is None:
        raise RegistryError(404, "user_not_found", "No user exists with that id.")
    owner = _owner_ref(user.id)

    saved_rows = session.execute(
        select(SavedScheme, Scheme)
        .join(Scheme, Scheme.id == SavedScheme.scheme_id)
        .where(SavedScheme.user_id == user.id)
        .order_by(SavedScheme.created_at)
    ).all()
    notification_rows = list(
        session.scalars(
            select(Notification)
            .where(Notification.user_id == user.id)
            .order_by(Notification.created_at)
        )
    )
    profiles = list(
        session.scalars(
            select(ApplicantProfile)
            .where(ApplicantProfile.owner_ref == owner)
            .order_by(ApplicantProfile.created_at)
        )
    )
    profile_ids = [profile.id for profile in profiles]
    assessments: list[ImpactAssessment] = []
    if profile_ids:
        assessments = list(
            session.scalars(
                select(ImpactAssessment)
                .where(ImpactAssessment.profile_id.in_(profile_ids))
                .order_by(ImpactAssessment.created_at)
            )
        )

    return {
        "format_version": "ruletrace-export-v1",
        "exported_at": datetime.now(UTC),
        "account": {
            "id": user.id,
            "email": user.email,
            "display_name": user.display_name,
            "role": user.role,
            "created_at": user.created_at,
        },
        "saved_schemes": [
            {
                "scheme_id": scheme.id,
                "scheme_key": scheme.scheme_key,
                "name": scheme.name,
                "saved_at": saved.created_at,
            }
            for saved, scheme in saved_rows
        ],
        "notifications": [
            {
                "created_at": item.created_at,
                "kind": item.kind,
                "title": item.title,
                "body": item.body,
                "link": item.link,
                "read_at": item.read_at,
            }
            for item in notification_rows
        ],
        "applicant_profiles": [
            {
                "id": profile.id,
                "facts": profile.facts,
                "facts_schema_version": profile.facts_schema_version,
                "as_of": profile.as_of,
                "consent_version": profile.consent_version,
                "consented_at": profile.consented_at,
                "created_at": profile.created_at,
            }
            for profile in profiles
        ],
        "impact_assessments": [
            {
                "id": assessment.id,
                "change_set_id": assessment.change_set_id,
                "outcome_class": assessment.outcome_class,
                "outcome_reason": assessment.outcome_reason,
                "rules_evaluated": assessment.rules_evaluated,
                "created_at": assessment.created_at,
            }
            for assessment in assessments
        ],
        "legal_acceptances": [
            {
                "document": row.document,
                "document_version": row.document_version,
                "source": row.source,
                "accepted_at": row.accepted_at,
            }
            for row in _acceptance_rows(session, user.id)
        ],
        "browser_storage_note": (
            "Cookie consent and display preferences are stored in your browser only and are not "
            "included in this server-side export. Clear them in Cookie settings."
        ),
    }


def delete_account(session: Session, principal: UserPrincipal, payload: DeletionRequest) -> dict:
    user = session.get(AppUser, principal.user_id)
    if user is None:
        raise RegistryError(404, "user_not_found", "No user exists with that id.")
    if not verify_password(payload.password, user.password_hash):
        raise RegistryError(403, "invalid_password", "The password is incorrect.")

    owner = _owner_ref(user.id)
    removed: dict[str, int] = {}

    try:
        profile_ids = list(
            session.scalars(select(ApplicantProfile.id).where(ApplicantProfile.owner_ref == owner))
        )
        assessment_ids: list[uuid.UUID] = []
        if profile_ids:
            assessment_ids = list(
                session.scalars(
                    select(ImpactAssessment.id).where(ImpactAssessment.profile_id.in_(profile_ids))
                )
            )
        if assessment_ids:
            removed["impact_factors"] = (
                session.execute(
                    delete(ImpactFactor).where(ImpactFactor.assessment_id.in_(assessment_ids))
                ).rowcount
                or 0
            )
            removed["impact_assessments"] = (
                session.execute(
                    delete(ImpactAssessment).where(ImpactAssessment.id.in_(assessment_ids))
                ).rowcount
                or 0
            )
        if profile_ids:
            removed["saved_scholarships"] = (
                session.execute(
                    delete(SavedScholarship).where(SavedScholarship.profile_id.in_(profile_ids))
                ).rowcount
                or 0
            )
            removed["applicant_profiles"] = (
                session.execute(
                    delete(ApplicantProfile).where(ApplicantProfile.id.in_(profile_ids))
                ).rowcount
                or 0
            )

        removed["saved_schemes"] = (
            session.execute(delete(SavedScheme).where(SavedScheme.user_id == user.id)).rowcount or 0
        )
        removed["notifications"] = (
            session.execute(delete(Notification).where(Notification.user_id == user.id)).rowcount
            or 0
        )
        removed["legal_acceptances"] = (
            session.execute(
                delete(LegalAcceptance).where(LegalAcceptance.user_id == user.id)
            ).rowcount
            or 0
        )
        removed["sessions"] = (
            session.execute(delete(UserSession).where(UserSession.user_id == user.id)).rowcount or 0
        )

        user_id = user.id
        session.delete(user)
        record_event(
            session,
            actor_type="user",
            actor_ref=principal.actor_ref,
            action="user.deleted",
            target_type="app_user",
            target_id=user_id,
            changes={"removed": removed, "retained": ["audit_event"]},
            reason="Account deleted by the account holder.",
        )
        session.commit()
    except Exception:
        session.rollback()
        raise

    return {
        "deleted": True,
        "removed": removed,
        "retained": [
            "audit_event",
        ],
    }


def registration_versions(payload: RegisterRequest) -> tuple[str, str]:
    return payload.terms_of_service_version, payload.privacy_policy_version
