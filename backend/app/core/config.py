"""Typed application settings loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import quote_plus

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

LogFormat = Literal["json", "console"]
Environment = Literal["development", "test", "production"]


class Settings(BaseSettings):
    """Runtime configuration.

    Every value can be supplied through an environment variable or a local ``.env``
    file (see ``.env.example``). No credential has a usable default. Production
    startup rejects empty or short credentials, debug mode and the API
    documentation endpoints.
    """

    # ``.env`` in the current directory wins; ``../.env`` supports running the
    # commands from ``backend/`` with a single repository-level env file.
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "RuleTrace API"
    app_env: Environment = "development"
    debug: bool = False
    enable_api_docs: bool = False
    api_v1_prefix: str = "/api/v1"

    log_level: str = "INFO"
    log_format: LogFormat = "json"

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    postgres_host: str = "127.0.0.1"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_user: str = "ruletrace"
    postgres_password: SecretStr = SecretStr("")
    postgres_db: str = "ruletrace"
    database_url: str | None = None
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_echo: bool = False

    admin_api_token: SecretStr | None = None

    # Coarse in-process rate limiting for the public applicant surface. Disable in
    # tests that exercise high-volume paths, never in production.
    rate_limit_enabled: bool = True
    auth_rate_limit_per_minute: int = Field(default=60, ge=1)
    portal_rate_limit_per_minute: int = Field(default=240, ge=1)
    impact_rate_limit_per_minute: int = Field(default=60, ge=1)
    # Hosts must end with one of these suffixes to be accepted as a government
    # source. Verification is still a human approval step; the suffix check only
    # rejects obviously non-government domains.
    source_domain_suffixes: str = "gov.in,nic.in,ac.in,edu.in,res.in"

    redis_url: str = "redis://127.0.0.1:6379/0"
    celery_broker_url: str | None = None
    celery_result_backend: str | None = None
    celery_task_always_eager: bool = False

    health_check_timeout_seconds: float = Field(default=3.0, gt=0, le=30)
    max_request_bytes: int = Field(default=1_000_000, ge=1024, le=10_000_000)

    # Document ingestion. The storage root must never be a served static directory.
    document_storage_path: str = "var/documents"
    max_document_bytes: int = Field(default=26_214_400, ge=1024, le=104_857_600)
    max_pdf_pages: int = Field(default=500, ge=1, le=5000)
    fetch_timeout_seconds: float = Field(default=20.0, gt=0, le=120)
    fetch_max_redirects: int = Field(default=3, ge=0, le=10)
    fetch_max_attempts: int = Field(default=3, ge=1, le=5)
    extraction_time_seconds: float = Field(default=30.0, gt=0, le=300)
    scanned_page_char_threshold: int = Field(default=25, ge=0, le=1000)
    ingestion_pipeline_version: str = "ingestion-v1"
    http_user_agent: str = "RuleTraceBot/0.1 (+https://ruletrace.example/bot)"

    # Rule extraction. Model and prompt identifiers are persisted on every run so a
    # historical extraction can be reproduced and compared.
    rule_pipeline_version: str = "rule-extraction-v1"
    rule_model_name: str = "ruletrace-deterministic-rules"
    rule_model_version: str = "1.0.0"
    rule_prompt_version: str = "rule-patterns-v1"
    rule_candidate_confidence: float = Field(default=0.85, ge=0.0, le=1.0)

    # Version comparison. Similarity is only used to propose an alignment; values
    # always come from the structured rules.
    rule_comparison_pipeline_version: str = "rule-comparison-v1"
    rule_alignment_similarity_threshold: float = Field(default=0.6, ge=0.0, le=1.0)

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        level = value.upper()
        allowed = {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}
        if level not in allowed:
            msg = f"LOG_LEVEL must be one of {sorted(allowed)}"
            raise ValueError(msg)
        return level

    @field_validator("database_url", mode="before")
    @classmethod
    def _empty_database_url_is_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("celery_broker_url", "celery_result_backend", mode="before")
    @classmethod
    def _empty_queue_url_is_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("admin_api_token", mode="before")
    @classmethod
    def _empty_admin_token_is_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def _guard_production(self) -> Settings:
        if self.app_env != "production":
            return self

        if self.debug:
            msg = "DEBUG must be false in production."
            raise ValueError(msg)
        if self.enable_api_docs:
            msg = (
                "ENABLE_API_DOCS must be false in production; Swagger and OpenAPI "
                "are debug surfaces."
            )
            raise ValueError(msg)

        password = self.postgres_password.get_secret_value()
        database_password = password
        if self.database_url is not None:
            database_password = make_url(self.database_url).password or ""
        if "REPLACE_ME" in database_password:
            msg = "Refusing to start in production with a template database password."
            raise ValueError(msg)
        if not database_password.strip() or len(database_password) < 16:
            msg = (
                "Refusing to start in production with an empty or short database "
                "password. Set a generated DATABASE_URL or POSTGRES_PASSWORD."
            )
            raise ValueError(msg)
        if "*" in self.cors_origin_list:
            msg = "Refusing to start in production with a wildcard CORS origin."
            raise ValueError(msg)
        if self.admin_api_token is None:
            msg = "ADMIN_API_TOKEN must be set in production for the source registry."
            raise ValueError(msg)
        if "REPLACE_ME" in self.admin_api_token.get_secret_value():
            msg = "Refusing to start in production with a template administrator token."
            raise ValueError(msg)
        if (
            not self.admin_api_token.get_secret_value().strip()
            or len(self.admin_api_token.get_secret_value()) < 32
        ):
            msg = "ADMIN_API_TOKEN must be at least 32 characters in production."
            raise ValueError(msg)
        if not self.source_domain_suffix_list:
            msg = "SOURCE_DOMAIN_SUFFIXES must not be empty in production."
            raise ValueError(msg)

        storage_root = Path(self.document_storage_path)
        if not storage_root.is_absolute():
            msg = "DOCUMENT_STORAGE_PATH must be an absolute path in production."
            raise ValueError(msg)
        if {"public", "static", "www", "htdocs"} & {part.lower() for part in storage_root.parts}:
            msg = "DOCUMENT_STORAGE_PATH must not be a publicly served directory."
            raise ValueError(msg)
        return self

    @property
    def sqlalchemy_url(self) -> str:
        """SQLAlchemy URL using the psycopg 3 driver."""
        if self.database_url:
            return self.database_url
        password = quote_plus(self.postgres_password.get_secret_value())
        user = quote_plus(self.postgres_user)
        return (
            f"postgresql+psycopg://{user}:{password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def source_domain_suffix_list(self) -> list[str]:
        return [
            suffix.strip().lower().lstrip(".")
            for suffix in self.source_domain_suffixes.split(",")
            if suffix.strip()
        ]

    @property
    def effective_broker_url(self) -> str:
        return self.celery_broker_url or self.redis_url

    @property
    def effective_result_backend(self) -> str:
        return self.celery_result_backend or self.redis_url

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Process-wide settings singleton (cleared in tests)."""
    return Settings()
