"""Structured logging configuration.

Two formats are supported:

* ``json``    — one JSON object per line, suitable for log aggregation.
* ``console`` — human-readable lines for local development.

Request correlation is carried by a context variable set in
:mod:`app.core.middleware`, so every log line emitted while handling a request
includes the same ``request_id`` without threading it through function calls.
"""

from __future__ import annotations

import json
import logging
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from app.core.config import Settings

request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)

_SERVICE_FIELD = "ruletrace"
_STANDARD_ATTRS = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__)


class JsonFormatter(logging.Formatter):
    """Renders log records as single-line JSON objects."""

    def __init__(self, environment: str) -> None:
        super().__init__()
        self.environment = environment

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        payload: dict[str, Any] = {
            "timestamp": timestamp,
            "level": record.levelname,
            "logger": record.name,
            "service": _SERVICE_FIELD,
            "environment": self.environment,
            "message": record.getMessage(),
        }

        request_id = request_id_ctx.get()
        if request_id:
            payload["request_id"] = request_id

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        for key, value in record.__dict__.items():
            if key not in _STANDARD_ATTRS and key not in payload and not key.startswith("_"):
                payload[key] = value

        return json.dumps(payload, default=str, ensure_ascii=True)


class ConsoleFormatter(logging.Formatter):
    """Human-readable formatter for local development."""

    def __init__(self, environment: str) -> None:
        super().__init__("%(asctime)s %(levelname)-8s %(name)s [%(request_id)s] %(message)s")
        self.environment = environment

    def format(self, record: logging.LogRecord) -> str:
        record.request_id = request_id_ctx.get() or "-"
        return super().format(record)


def configure_logging(settings: Settings) -> None:
    """Install the process-wide log handler. Safe to call more than once."""
    level = getattr(logging, settings.log_level, logging.INFO)
    root = logging.getLogger()

    for handler in list(root.handlers):
        root.removeHandler(handler)

    handler = logging.StreamHandler(stream=sys.stdout)
    if settings.log_format == "json":
        handler.setFormatter(JsonFormatter(environment=settings.app_env))
    else:
        handler.setFormatter(ConsoleFormatter(environment=settings.app_env))

    root.addHandler(handler)
    root.setLevel(level)

    # Uvicorn installs its own handlers before the app is imported. Clear them so
    # every record flows through the single structured handler above.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True

    # Third-party libraries are noisy at INFO in this service.
    for name in ("celery", "kombu", "botocore", "urllib3"):
        logging.getLogger(name).setLevel(logging.WARNING)
