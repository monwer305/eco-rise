"""How often one person may try invite codes: 10 a minute, preview and join together (ADR 0013).

Only to limit load: a code's 80 random bits are what stops guessing. So Redis is used when it's
there and answers, and otherwise a window in this process, which may forget people under pressure.
"""

from __future__ import annotations

import hashlib
import uuid

from fastapi import HTTPException, status
from redis.asyncio import Redis

from eco_common.errors import api_error
from eco_common.rate_limit import RedisSlidingWindowRateLimiter, SlidingWindowRateLimiter
from app.config_utils import ConfigMapper
from app.logging_config import get_logger

log = get_logger(__name__)

LIMIT = 10
WINDOW_SECONDS = 60
MAX_PEOPLE = 10_000
REDIS_TIMEOUT_SECONDS = 0.5


class BoundedWindow(SlidingWindowRateLimiter):
    """The in-process limiter, remembering only the MAX_PEOPLE seen last."""

    async def hit(self, key: str) -> None:
        await super().hit(key)
        self._requests[key] = self._requests.pop(key)  # to the end: last seen
        while len(self._requests) > MAX_PEOPLE:
            del self._requests[next(iter(self._requests))]


_window = BoundedWindow(LIMIT, WINDOW_SECONDS)
_redis: tuple[str, RedisSlidingWindowRateLimiter] | None = None


def reset() -> None:
    global _window, _redis
    _window, _redis = BoundedWindow(LIMIT, WINDOW_SECONDS), None


def _shared(url: str) -> RedisSlidingWindowRateLimiter:
    global _redis
    if _redis is None or _redis[0] != url:
        client = Redis.from_url(
            url, socket_timeout=REDIS_TIMEOUT_SECONDS, socket_connect_timeout=REDIS_TIMEOUT_SECONDS
        )
        limiter = RedisSlidingWindowRateLimiter(
            url, limit=LIMIT, window_seconds=WINDOW_SECONDS, namespace="circle_codes", redis_client=client
        )
        _redis = (url, limiter)
    return _redis[1]


async def _hit(key: str) -> None:
    url = ConfigMapper.get().REDIS_URL
    if url:
        try:
            return await _shared(url).hit(key)
        except HTTPException:
            raise
        except Exception as exc:  # whatever is wrong with Redis, joining goes on
            log.warning("Redis unavailable; limiting invite codes in-process", extra={"error": type(exc).__name__})
    return await _window.hit(key)


async def limit_codes(user_id: uuid.UUID) -> None:
    """Count one try; a 429 once there were too many."""
    try:
        await _hit(hashlib.sha256(user_id.bytes).hexdigest())  # keys can end up in logs: not the id
    except HTTPException as exc:
        raise api_error(
            status.HTTP_429_TOO_MANY_REQUESTS, "rate_limited", "Too many tries. Please wait a minute",
            headers={"Retry-After": str(WINDOW_SECONDS)},
        ) from exc
