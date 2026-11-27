"""Shared test fixtures.

The suite must pass with no PostgreSQL or Redis running:

* readiness probes are replaced with fakes;
* registry tests run against an in-memory SQLite database created from the
  declarative models (PostgreSQL-specific types use SQLite variants);
* engine/client creation remains lazy.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings, get_settings
from app.core.db import dispose_engine, get_db_session
from app.core.rate_limit import reset_rate_limits
from app.core.redis import close_redis
from app.main import create_app
from app.models import Base

TEST_ADMIN_TOKEN = "test-admin-token-0123456789abcdef"


@pytest.fixture(autouse=True)
def _reset_process_caches() -> Iterator[None]:
    get_settings.cache_clear()
    reset_rate_limits()
    yield
    reset_rate_limits()
    dispose_engine()
    close_redis()
    get_settings.cache_clear()


@pytest.fixture()
def settings() -> Settings:
    return Settings(
        _env_file=None,
        app_env="test",
        log_format="console",
        database_url="postgresql+psycopg://ruletrace:test@127.0.0.1:5432/ruletrace_test",
        redis_url="redis://127.0.0.1:6379/15",
        celery_task_always_eager=True,
        admin_api_token=TEST_ADMIN_TOKEN,
        source_domain_suffixes="gov.in,nic.in,ac.in,edu.in,res.in",
    )


@pytest.fixture()
def engine() -> Iterator[Engine]:
    test_engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(test_engine)
    yield test_engine
    Base.metadata.drop_all(test_engine)
    test_engine.dispose()


@pytest.fixture()
def db_session(engine: Engine) -> Iterator[Session]:
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with session_factory() as session:
        yield session


@pytest.fixture()
def client(settings: Settings, engine: Engine) -> Iterator[TestClient]:
    app = create_app(settings)
    session_factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_session() -> Iterator[Session]:
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = override_session

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def admin_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TEST_ADMIN_TOKEN}"}
