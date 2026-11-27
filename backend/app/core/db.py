"""Database engine and session management.

The engine is created lazily so that importing the application (for example in
tests or during migrations) never opens a connection.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _engine_for(
    url: str,
    pool_size: int,
    max_overflow: int,
    echo: bool,
    connect_timeout: int,
) -> Engine:
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_recycle=1800,
        echo=echo,
        future=True,
        # Fail readiness quickly when PostgreSQL is unreachable instead of
        # blocking the probe on the operating system's TCP timeout.
        connect_args={
            "connect_timeout": connect_timeout,
            "application_name": "ruletrace-api",
        },
    )


def get_engine(settings: Settings | None = None) -> Engine:
    """Return the process-wide engine for the configured database."""
    settings = settings or get_settings()
    return _engine_for(
        settings.sqlalchemy_url,
        settings.db_pool_size,
        settings.db_max_overflow,
        settings.db_echo,
        max(1, int(settings.health_check_timeout_seconds)),
    )


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_db_session() -> Iterator[Session]:
    """FastAPI dependency yielding a request-scoped session."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def ping_database(settings: Settings | None = None) -> bool:
    """Return ``True`` when a trivial query succeeds.

    Connection and statement timeouts are governed by the database URL and the
    server configuration; this probe never retries, so a stuck dependency fails
    readiness quickly instead of hanging the request.
    """
    settings = settings or get_settings()
    try:
        with get_engine(settings).connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError:
        logger.warning("database readiness check failed", exc_info=True)
        return False


def dispose_engine() -> None:
    """Dispose pooled connections (called on application shutdown)."""
    if _engine_for.cache_info().currsize:
        get_engine().dispose()
