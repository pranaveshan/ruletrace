"""Structured log formatting."""

from __future__ import annotations

import json
import logging

from app.core.logging import ConsoleFormatter, JsonFormatter, request_id_ctx


def _record(message: str, args: tuple[object, ...] = ()) -> logging.LogRecord:
    return logging.LogRecord(
        name="app.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=10,
        msg=message,
        args=args,
        exc_info=None,
    )


def test_json_formatter_emits_single_json_object() -> None:
    payload = json.loads(JsonFormatter(environment="test").format(_record("started %s", ("ok",))))

    assert payload["message"] == "started ok"
    assert payload["level"] == "INFO"
    assert payload["logger"] == "app.test"
    assert payload["service"] == "ruletrace"
    assert payload["environment"] == "test"
    assert payload["timestamp"].endswith("Z")
    assert "request_id" not in payload


def test_json_formatter_includes_request_id_from_context() -> None:
    token = request_id_ctx.set("req-abc")
    try:
        payload = json.loads(JsonFormatter(environment="test").format(_record("hello")))
    finally:
        request_id_ctx.reset(token)

    assert payload["request_id"] == "req-abc"


def test_json_formatter_includes_extra_fields() -> None:
    record = _record("request completed")
    record.http_status = 200  # type: ignore[attr-defined]

    payload = json.loads(JsonFormatter(environment="test").format(record))

    assert payload["http_status"] == 200


def test_console_formatter_renders_missing_request_id() -> None:
    rendered = ConsoleFormatter(environment="test").format(_record("hello"))

    assert "hello" in rendered
    assert "[-]" in rendered
