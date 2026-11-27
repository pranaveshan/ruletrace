"""Authentication and role-based authorization.

Two credentials exist:

* the bootstrap **administrator token** (``ADMIN_API_TOKEN``) used by operations
  tooling, and
* opaque **user session tokens** issued by ``/auth/login``. Only a SHA-256 hash of
  a session token is stored, so a database read cannot replay a session.

Administrator routes accept the bootstrap token or a session belonging to a user
whose role is ``admin``. Ordinary users therefore cannot reach registry,
verification, publication or audit endpoints.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db_session
from app.models.portal import UserSession
from app.models.user import AppUser

ADMIN_ROLES = frozenset({"admin"})
REVIEW_ROLES = frozenset({"admin", "verifier", "publisher", "extractor_reviewer"})

SessionDep = Annotated[Session, Depends(get_db_session)]
AuthorizationHeader = Annotated[str | None, Header()]


@dataclass(frozen=True)
class AdminPrincipal:
    actor_type: str
    actor_ref: str


@dataclass(frozen=True)
class UserPrincipal:
    user_id: uuid.UUID
    email: str
    role: str
    actor_ref: str


def _fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:12]


def token_hash(token: str) -> str:
    return hashlib.sha256(token.strip().encode("utf-8")).hexdigest()


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _bearer_token(authorization: str | None) -> str | None:
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def resolve_session_user(session: Session, token: str) -> AppUser | None:
    row = session.scalar(select(UserSession).where(UserSession.token_hash == token_hash(token)))
    if row is None or row.revoked_at is not None:
        return None
    if _aware(row.expires_at) <= datetime.now(UTC):
        return None
    user = session.get(AppUser, row.user_id)
    if user is None or user.deleted_at is not None or not user.is_active:
        return None
    return user


def get_current_user(
    session: SessionDep,
    authorization: AuthorizationHeader = None,
) -> UserPrincipal:
    token = _bearer_token(authorization)
    if token is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer session token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user = resolve_session_user(session, token)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return UserPrincipal(
        user_id=user.id,
        email=user.email,
        role=user.role,
        actor_ref=f"user:{user.id}",
    )


def require_roles(*roles: str) -> Callable[[UserPrincipal], UserPrincipal]:
    allowed = frozenset(roles)

    def dependency(
        current: Annotated[UserPrincipal, Depends(get_current_user)],
    ) -> UserPrincipal:
        if current.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This account does not have the required role.",
            )
        return current

    return dependency


def require_admin(
    request: Request,
    session: SessionDep,
    authorization: AuthorizationHeader = None,
) -> AdminPrincipal:
    """Accept the bootstrap administrator token or an ``admin`` user session."""
    settings = request.app.state.settings
    configured = settings.admin_api_token
    token = _bearer_token(authorization)

    if (
        token is not None
        and configured is not None
        and secrets.compare_digest(token, configured.get_secret_value())
    ):
        return AdminPrincipal(
            actor_type="admin_token",
            actor_ref=f"admin-token:{_fingerprint(token)}",
        )

    if token is not None:
        user = resolve_session_user(session, token)
        if user is not None:
            if user.role not in ADMIN_ROLES:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Administrator role required.",
                )
            return AdminPrincipal(actor_type="user", actor_ref=f"user:{user.id}")

    if configured is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Administrator authentication is not configured on this deployment.",
        )
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing or invalid administrator credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )
