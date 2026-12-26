"""The boards' cache: in Redis if ``REDIS_URL`` is set, else in this process.

Never both: replicas can't clear each other's memory, so boards that disagree would be worse than no
cache. While Redis is away or slow, reads miss and writes and clears do nothing. What a missed clear
leaves in Redis is stale until its TTL at most. Only the type of an error is logged: its text can
quote ``REDIS_URL``, which holds a password.
"""

from __future__ import annotations

import json
import time
from typing import Any

from redis.asyncio import Redis

from app.config_utils import ConfigMapper
from app.logging_config import get_logger

log = get_logger(__name__)

_redis_client: Redis | None = None
REDIS_TIMEOUT_SECONDS = 0.5  # to connect, and for each answer
_memory_cache: dict[str, tuple[float, Any]] = {}


def _warn(action: str, exc: Exception) -> None:
    log.warning("Redis unavailable; going on without it", extra={"action": action, "error": type(exc).__name__})


async def get_cache_client() -> Redis | None:
    global _redis_client

    settings = ConfigMapper.get()
    if not settings.REDIS_URL:
        if _redis_client is not None:
            await _redis_client.close()
            _redis_client = None
        return None

    if _redis_client is not None:
        return _redis_client

    timeouts = {"socket_timeout": REDIS_TIMEOUT_SECONDS, "socket_connect_timeout": REDIS_TIMEOUT_SECONDS}
    client = None
    try:
        client = Redis.from_url(settings.REDIS_URL, decode_responses=True, **timeouts)
        await client.ping()
        # Kept only once it has answered; another request may have been first meanwhile.
        if _redis_client is None:
            _redis_client = client
            log.info("Redis client initialised for leaderboard cache")
    except Exception as exc:
        _warn("connect", exc)
    finally:  # also when cancelled: a caller's own timeout
        if client is not None and client is not _redis_client:
            await client.aclose()
    return _redis_client


async def cache_set(key: str, value: Any, ttl: int) -> None:
    if not ConfigMapper.get().REDIS_URL:
        _memory_cache[key] = (time.monotonic() + ttl, value)
        return
    try:
        client = await get_cache_client()
        if client:
            await client.set(key, json.dumps(value), ex=ttl)
    except Exception as exc:
        _warn("set", exc)


async def cache_get(key: str) -> Any | None:
    if ConfigMapper.get().REDIS_URL:
        try:
            client = await get_cache_client()
            payload = await client.get(key) if client else None
            return json.loads(payload) if payload else None
        except Exception as exc:
            _warn("get", exc)
            return None

    cached = _memory_cache.get(key)
    if not cached:
        return None
    expires, data = cached
    if time.monotonic() > expires:
        _memory_cache.pop(key, None)
        return None
    return data


async def cache_clear(*keys: str) -> None:
    for key in keys:
        _memory_cache.pop(key, None)
    try:
        client = await get_cache_client()
        if client and keys:
            await client.delete(*keys)
    except Exception as exc:
        _warn("clear", exc)
