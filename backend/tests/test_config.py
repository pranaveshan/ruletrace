"""Configuration parsing and production safety guards."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings

PROD_DB_URL = "postgresql+psycopg://u:" + "x" * 40 + "@db:5432/rt"


def test_database_url_is_composed_and_escaped() -> None:
    settings = Settings(
        _env_file=None,
        postgres_user="user",
        postgres_password="p@ss word",
        postgres_host="db",
        postgres_port=5433,
        postgres_db="ruletrace",
        database_url=None,
    )

    assert settings.sqlalchemy_url == "postgresql+psycopg://user:p%40ss+word@db:5433/ruletrace"


def test_explicit_database_url_wins() -> None:
    settings = Settings(
        _env_file=None,
        database_url="postgresql+psycopg://explicit:secret@example:5432/other",
        postgres_host="ignored",
    )

    assert settings.sqlalchemy_url == "postgresql+psycopg://explicit:secret@example:5432/other"


def test_empty_database_url_falls_back_to_components() -> None:
    settings = Settings(_env_file=None, database_url="", postgres_host="localhost")

    assert settings.sqlalchemy_url.startswith("postgresql+psycopg://ruletrace:")
    assert "@localhost:5432/ruletrace" in settings.sqlalchemy_url


def test_redis_urls_fall_back_to_broker_defaults() -> None:
    settings = Settings(
        _env_file=None,
        redis_url="redis://cache:6379/2",
        celery_broker_url="",
        celery_result_backend="",
    )

    assert settings.effective_broker_url == "redis://cache:6379/2"
    assert settings.effective_result_backend == "redis://cache:6379/2"


def test_cors_origins_are_split_and_trimmed() -> None:
    settings = Settings(
        _env_file=None,
        cors_origins=" http://localhost:5173 , https://ruletrace.example ",
    )

    assert settings.cors_origin_list == [
        "http://localhost:5173",
        "https://ruletrace.example",
    ]


def test_production_rejects_a_short_database_password() -> None:
    with pytest.raises(ValidationError, match="empty or short database password"):
        Settings(
            _env_file=None,
            app_env="production",
            postgres_password="short",
            database_url=None,
        )


def test_production_rejects_an_empty_database_password() -> None:
    with pytest.raises(ValidationError, match="empty or short database password"):
        Settings(
            _env_file=None,
            app_env="production",
            postgres_password="",
            database_url=None,
        )


def test_production_rejects_debug_mode() -> None:
    with pytest.raises(ValidationError, match="DEBUG must be false"):
        Settings(
            _env_file=None,
            app_env="production",
            debug=True,
            database_url=PROD_DB_URL,
            admin_api_token="p" * 40,
            document_storage_path="C:\\srv\\documents",
        )


def test_production_rejects_enabled_api_docs() -> None:
    with pytest.raises(ValidationError, match="ENABLE_API_DOCS"):
        Settings(
            _env_file=None,
            app_env="production",
            enable_api_docs=True,
            database_url=PROD_DB_URL,
            admin_api_token="p" * 40,
            document_storage_path="C:\\srv\\documents",
        )


def test_default_settings_do_not_contain_credentials() -> None:
    settings = Settings(_env_file=None)

    assert settings.postgres_password.get_secret_value() == ""
    assert settings.admin_api_token is None
    assert settings.enable_api_docs is False


def test_production_rejects_a_short_password_in_url() -> None:
    with pytest.raises(ValidationError, match="empty or short database password"):
        Settings(
            _env_file=None,
            app_env="production",
            database_url="postgresql+psycopg://u:short@db:5432/rt",
        )


def test_production_rejects_template_credentials() -> None:
    with pytest.raises(ValidationError, match="template database password"):
        Settings(
            _env_file=None,
            app_env="production",
            database_url="postgresql+psycopg://u:REPLACE_ME_GENERATE_A_RANDOM_PASSWORD@db:5432/rt",
            admin_api_token="p" * 40,
            document_storage_path="C:\\srv\\documents",
        )

    with pytest.raises(ValidationError, match="template administrator token"):
        Settings(
            _env_file=None,
            app_env="production",
            database_url=PROD_DB_URL,
            admin_api_token="REPLACE_ME_GENERATE_A_RANDOM_ADMIN_TOKEN",
            document_storage_path="C:\\srv\\documents",
        )


def test_production_rejects_wildcard_cors() -> None:
    with pytest.raises(ValidationError, match="wildcard CORS"):
        Settings(
            _env_file=None,
            app_env="production",
            database_url=PROD_DB_URL,
            cors_origins="*",
        )


def test_production_accepts_explicit_credentials(tmp_path) -> None:
    settings = Settings(
        _env_file=None,
        app_env="production",
        database_url=PROD_DB_URL,
        cors_origins="https://ruletrace.example",
        admin_api_token="p" * 40,
        document_storage_path=str(tmp_path / "documents"),
    )

    assert settings.is_production
    assert settings.cors_origin_list == ["https://ruletrace.example"]


def test_production_requires_absolute_document_storage(tmp_path) -> None:
    with pytest.raises(ValidationError, match="absolute path"):
        Settings(
            _env_file=None,
            app_env="production",
            database_url=PROD_DB_URL,
            cors_origins="https://ruletrace.example",
            admin_api_token="p" * 40,
            document_storage_path="var/documents",
        )


def test_production_rejects_public_document_storage(tmp_path) -> None:
    with pytest.raises(ValidationError, match="publicly served"):
        Settings(
            _env_file=None,
            app_env="production",
            database_url=PROD_DB_URL,
            cors_origins="https://ruletrace.example",
            admin_api_token="p" * 40,
            document_storage_path=str(tmp_path / "public" / "documents"),
        )


def test_invalid_log_level_is_rejected() -> None:
    with pytest.raises(ValidationError, match="LOG_LEVEL"):
        Settings(_env_file=None, log_level="verbose")
