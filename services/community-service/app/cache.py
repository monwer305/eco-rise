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
    client = Redis.from_url(settings.REDIS_URL, decode_responses=True, **timeouts)
    try:
        await client.ping()
        # Kept only once it has answered; another request may have been first meanwhile.
        if _redis_client is None:
            _redis_client = client
            log.info("Redis client initialised for leaderboard cache")
    except Exception as exc:  # pragma: no cover - connectivity issues
        log.warning(
            "Redis unavailable; falling back to in-memory cache",
            extra={"error": str(exc)},
        )
    finally:  # also when cancelled: a caller's own timeout
        if client is not _redis_client:
            await client.aclose()
    return _redis_client


async def cache_set(key: str, value: Any, ttl: int) -> None:
    client = await get_cache_client()
    if client:
        await client.set(key, json.dumps(value), ex=ttl)
    else:
        _memory_cache[key] = (time.monotonic() + ttl, value)


async def cache_get(key: str) -> Any | None:
    client = await get_cache_client()
    if client:
        payload = await client.get(key)
        if payload:
            return json.loads(payload)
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
    client = await get_cache_client()
    if client and keys:
        await client.delete(*keys)
    for key in keys:
        _memory_cache.pop(key, None)
