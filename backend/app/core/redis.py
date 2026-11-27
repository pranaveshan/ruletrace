"""Redis client lifecycle and readiness probing."""

from __future__ import annotations

import logging
from functools import lru_cache

from redis import Redis
from redis.exceptions import RedisError

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _client_for(url: str, timeout_seconds: float) -> Redis:
    return Redis.from_url(
        url,
        decode_responses=True,
        socket_connect_timeout=timeout_seconds,
        socket_timeout=timeout_seconds,
        health_check_interval=30,
    )


def get_redis(settings: Settings | None = None) -> Redis:
    settings = settings or get_settings()
    return _client_for(settings.redis_url, settings.health_check_timeout_seconds)


def ping_redis(settings: Settings | None = None) -> bool:
    """Return ``True`` when the configured Redis instance answers PING."""
    try:
        return bool(get_redis(settings).ping())
    except RedisError:
        logger.warning("redis readiness check failed", exc_info=True)
        return False


def close_redis() -> None:
    if _client_for.cache_info().currsize:
        get_redis().close()
