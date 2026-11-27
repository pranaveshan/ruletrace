"""Small in-process fixed-window rate limiter.

Used only on the applicant-facing authentication, portal and impact routes. It is
deliberately not a distributed limiter: one process keeps one window per client
key. Production deployments with multiple workers should put a shared limiter at
the edge; this layer still protects a single process from trivial abuse.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable

from fastapi import Request

from app.core.errors import RegistryError

_WINDOW_SECONDS = 60
_WINDOWS: dict[tuple[str, str], deque[float]] = {}


def reset_rate_limits() -> None:
    """Clear all windows (tests and development only)."""
    _WINDOWS.clear()


def _client_key(request: Request) -> str:
    return request.client.host if request.client is not None else "unknown"


def rate_limit(bucket: str, limit_attr: str) -> Callable[[Request], None]:
    """Build a dependency enforcing ``settings.<limit_attr>`` requests per minute."""

    def dependency(request: Request) -> None:
        settings = request.app.state.settings
        if not settings.rate_limit_enabled:
            return
        limit = int(getattr(settings, limit_attr))
        key = (bucket, _client_key(request))
        now = time.monotonic()
        window = _WINDOWS.setdefault(key, deque())
        while window and now - window[0] >= _WINDOW_SECONDS:
            window.popleft()
        if len(window) >= limit:
            raise RegistryError(
                429,
                "rate_limited",
                "Too many requests. Wait a minute and try again.",
            )
        window.append(now)

    return dependency
