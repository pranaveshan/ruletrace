"""Local credential authentication with hashed passwords and opaque sessions.

Passwords use PBKDF2-HMAC-SHA256 with a per-user salt. Session tokens are random
and only their SHA-256 hash is persisted. Registration always creates a ``reader``;
roles are never accepted from the client.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import RegistryError
from app.core.security import token_hash
from app.models.portal import UserSession
from app.models.user import AppUser
from app.modules.audit.service import record_event
from app.modules.auth.schemas import LoginRequest, RegisterRequest

_PBKDF2_ITERATIONS = 210_000
_SESSION_TTL = timedelta(days=7)


def _now() -> datetime:
    return datetime.now(UTC)


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt), _PBKDF2_ITERATIONS
    ).hex()
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt}${digest}"


# Verified for unknown accounts so login timing does not reveal whether an email
# is registered. The value is random per process and never matches user input.
_DUMMY_PASSWORD_HASH = hash_password(secrets.token_urlsafe(32))


def verify_password(password: str, encoded: str | None) -> bool:
    if not encoded:
        return False
    try:
        algorithm, iterations, salt, expected = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt), int(iterations)
        ).hex()
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest, expected)


def _normalize_email(email: str) -> str:
    return email.strip().lower()


def _user_by_email(session: Session, email: str) -> AppUser | None:
    return session.scalar(select(AppUser).where(AppUser.email == _normalize_email(email)))


def _issue_session(session: Session, user: AppUser) -> tuple[str, datetime]:
    token = secrets.token_urlsafe(32)
    expires_at = _now() + _SESSION_TTL
    session.add(
        UserSession(
            user_id=user.id,
            token_hash=token_hash(token),
            created_at=_now(),
            expires_at=expires_at,
        )
    )
    session.flush()
    return token, expires_at


def register_user(session: Session, payload: RegisterRequest) -> tuple[AppUser, str, datetime]:
    # Imported here to avoid a module cycle: the legal service verifies passwords.
    from app.modules.legal.service import assert_current_versions, record_acceptance

    assert_current_versions(payload.terms_of_service_version, payload.privacy_policy_version)
    email = _normalize_email(payload.email)
    if _user_by_email(session, email) is not None:
        raise RegistryError(
            409, "email_already_registered", "An account with that email already exists."
        )
    user = AppUser(
        subject_id=f"local:{uuid.uuid4()}",
        email=email,
        display_name=payload.display_name,
        role="reader",
        is_active=True,
        mfa_required=False,
        password_hash=hash_password(payload.password),
    )
    session.add(user)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise RegistryError(
            409, "email_already_registered", "An account with that email already exists."
        ) from exc

    token, expires_at = _issue_session(session, user)
    record_acceptance(
        session,
        user,
        terms_version=payload.terms_of_service_version,
        privacy_version=payload.privacy_policy_version,
        source="registration",
        actor_type="user",
        actor_ref=f"user:{user.id}",
    )
    record_event(
        session,
        actor_type="user",
        actor_ref=f"user:{user.id}",
        action="auth.registered",
        target_type="app_user",
        target_id=user.id,
        changes={"role": user.role},
        reason="Local account created. Role is assigned server-side.",
    )
    session.commit()
    return user, token, expires_at


def login_user(session: Session, payload: LoginRequest) -> tuple[AppUser, str, datetime]:
    user = _user_by_email(session, payload.email)
    encoded = user.password_hash if user is not None else _DUMMY_PASSWORD_HASH
    password_ok = verify_password(payload.password, encoded)
    if user is None or not password_ok:
        raise RegistryError(401, "invalid_credentials", "Invalid email or password.")
    if not user.is_active or user.deleted_at is not None:
        raise RegistryError(403, "account_inactive", "This account is not active.")

    user.last_login_at = _now()
    token, expires_at = _issue_session(session, user)
    record_event(
        session,
        actor_type="user",
        actor_ref=f"user:{user.id}",
        action="auth.login",
        target_type="app_user",
        target_id=user.id,
        changes={"role": user.role},
        reason="Local login succeeded.",
    )
    session.commit()
    return user, token, expires_at


def logout_user(session: Session, authorization: str | None, user: AppUser) -> None:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise RegistryError(401, "invalid_session", "Missing bearer session token.")
    row = session.scalar(
        select(UserSession).where(UserSession.token_hash == token_hash(token.strip()))
    )
    if row is None or row.revoked_at is not None:
        raise RegistryError(401, "invalid_session", "This session is not active.")
    row.revoked_at = _now()
    record_event(
        session,
        actor_type="user",
        actor_ref=f"user:{user.id}",
        action="auth.logout",
        target_type="app_user",
        target_id=user.id,
        changes={},
        reason="Session revoked by the account owner.",
    )
    session.commit()


def get_user_or_404(session: Session, user_id: uuid.UUID) -> AppUser:
    user = session.get(AppUser, user_id)
    if user is None:
        raise RegistryError(404, "user_not_found", "No user exists with that id.")
    return user
