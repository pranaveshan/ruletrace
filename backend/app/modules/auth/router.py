"""Registration, login, logout and current-user endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Response, status
from sqlalchemy.orm import Session

from app.core.db import get_db_session
from app.core.rate_limit import rate_limit
from app.core.security import UserPrincipal, get_current_user
from app.modules.auth import service
from app.modules.auth.schemas import AuthResponse, LoginRequest, RegisterRequest, UserRead

router = APIRouter()

SessionDep = Annotated[Session, Depends(get_db_session)]
CurrentUser = Annotated[UserPrincipal, Depends(get_current_user)]
AuthRateLimit = Annotated[None, Depends(rate_limit("auth", "auth_rate_limit_per_minute"))]


@router.post(
    "/auth/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register an applicant account",
)
def register(
    payload: RegisterRequest,
    session: SessionDep,
    _: AuthRateLimit,
) -> AuthResponse:
    user, token, expires_at = service.register_user(session, payload)
    return AuthResponse(
        access_token=token,
        expires_at=expires_at,
        user=UserRead.model_validate(user),
    )


@router.post(
    "/auth/login",
    response_model=AuthResponse,
    summary="Log in and receive a bearer session token",
)
def login(payload: LoginRequest, session: SessionDep, _: AuthRateLimit) -> AuthResponse:
    user, token, expires_at = service.login_user(session, payload)
    return AuthResponse(
        access_token=token,
        expires_at=expires_at,
        user=UserRead.model_validate(user),
    )


@router.post(
    "/auth/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke the current session",
)
def logout(
    session: SessionDep,
    current: CurrentUser,
    authorization: str | None = Header(default=None),
) -> Response:
    service.logout_user(session, authorization, service.get_user_or_404(session, current.user_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/auth/me", response_model=UserRead, summary="Current authenticated user")
def me(session: SessionDep, current: CurrentUser) -> UserRead:
    return UserRead.model_validate(service.get_user_or_404(session, current.user_id))
