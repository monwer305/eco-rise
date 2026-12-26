"""Shared rate limiting utilities."""

from __future__ import annotations

import asyncio
import hashlib
import math
import time
import uuid
from collections import deque
from typing import Deque, Dict

from fastapi import HTTPException, status
from redis.asyncio import Redis

from .logging import get_logger

log = get_logger(__name__)

MAX_KEYS = 10_000  # remembered in one process
REDIS_TIMEOUT_SECONDS = 0.5  # for a whole call: name lookup, connecting and answering
REDIS_RETRY_SECONDS = 5.0
WARN_EVERY_SECONDS = 60.0


def _refused(retry_after_seconds: float) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="Rate limit exceeded. Please try again later.",
        headers={"Retry-After": str(max(1, math.ceil(retry_after_seconds)))},
    )


class SlidingWindowRateLimiter:
    """In this process, remembering only the ``max_keys`` seen last."""

    def __init__(self, limit: int, window_seconds: float, max_keys: int = MAX_KEYS) -> None:
        self.limit = max(limit, 1)
        self.window_seconds = window_seconds
        self.max_keys = max_keys
        self._requests: Dict[str, Deque[float]] = {}  # least recently seen first
        self._lock = asyncio.Lock()

    async def hit(self, key: str) -> None:
        now = time.monotonic()
        window_start = now - self.window_seconds
        async with self._lock:
            entries = self._requests[key] = self._requests.pop(key, None) or deque()  # to the end
            while len(self._requests) > self.max_keys:
                del self._requests[next(iter(self._requests))]
            while entries and entries[0] < window_start:
                entries.popleft()
            if len(entries) >= self.limit:
                raise _refused(entries[0] + self.window_seconds - now)
            entries.append(now)

    def configure(self, limit: int, window_seconds: float | None = None) -> None:
        self.limit = max(limit, 1)
        if window_seconds is not None and window_seconds > 0:
            self.window_seconds = window_seconds


class RedisSlidingWindowRateLimiter:
    """Distributed sliding window limiter backed by Redis sorted sets."""

    def __init__(
        self,
        redis_url: str,
        *,
        limit: int,
        window_seconds: float,
        namespace: str = "rate_limit",
        redis_client: Redis | None = None,
    ) -> None:
        self.limit = max(limit, 1)
        self.window_seconds = window_seconds
        self.namespace = namespace
        self._client: Redis = redis_client or Redis.from_url(redis_url, decode_responses=False)

        # Lua script keeps the operation atomic:
        # 1. Remove entries outside the window
        # 2. Count remaining entries
        # 3. If limit reached, return minus the milliseconds until the oldest one ends (<= -1)
        # 4. Otherwise add the new hit and set expiry, return remaining quota (>= 0)
        # (Returning 0 for "limit reached" made the last allowed hit look rejected,
        # so only limit-1 requests got through.)
        self._lua = """
        local key = KEYS[1]
        local now = tonumber(ARGV[1])
        local window = tonumber(ARGV[2])
        local limit = tonumber(ARGV[3])
        local member = ARGV[4]

        redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
        local count = redis.call('ZCARD', key)
        if count >= limit then
            local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
            return -math.max(1, math.ceil(tonumber(oldest[2]) + window - now))
        end

        redis.call('ZADD', key, now, member)
        redis.call('PEXPIRE', key, math.ceil(window))
        return limit - (count + 1)
        """

    @property
    def window_milliseconds(self) -> int:
        return int(self.window_seconds * 1000)

    async def hit(self, key: str) -> None:
        now_ms = int(time.time() * 1000)
        redis_key = f"{self.namespace}:{key}"
        member = f"{now_ms}:{uuid.uuid4().hex}"
        remaining = await self._client.eval(
            self._lua,
            1,
            redis_key,
            now_ms,
            self.window_milliseconds,
            self.limit,
            member,
        )
        if remaining < 0:
            raise _refused(-remaining / 1000)

    async def aclose(self) -> None:
        await self._client.close()

    def configure(self, limit: int, window_seconds: float | None = None) -> None:
        self.limit = max(limit, 1)
        if window_seconds is not None and window_seconds > 0:
            self.window_seconds = window_seconds


class FallbackRateLimiter:
    """In Redis when there is one and it answers, else in this process with the same limit.

    Redis can never fail a request, and hardly delay one: a call gets ``REDIS_TIMEOUT_SECONDS``, and
    after a failure everyone counts here for ``REDIS_RETRY_SECONDS``, then one request tries it again.
    The two counts are separate, so an outage can give someone a second allowance: use this
    where the limit only protects against load. Keys are hashed (they hold ids and addresses).
    """

    def __init__(self, redis_url: str | None, *, limit: int, window_seconds: float, namespace: str) -> None:
        self._url = redis_url
        self._namespace = namespace
        self._local = SlidingWindowRateLimiter(limit, window_seconds)
        self._shared: RedisSlidingWindowRateLimiter | None = None
        self._down = False
        self._retry_at = 0.0
        self._warned_at = -math.inf

    async def hit(self, key: str) -> None:
        """Count one try; HTTPException 429 with ``Retry-After`` once there were too many."""
        hashed = hashlib.sha256(key.encode()).hexdigest()
        if not await self._hit_shared(hashed):
            await self._local.hit(hashed)

    async def _hit_shared(self, key: str) -> bool:
        """Whether Redis counted it; raises the 429 when it says so."""
        if not self._url:
            return False
        if self._down:
            if time.monotonic() < self._retry_at:
                return False
            self._retry_at = time.monotonic() + REDIS_RETRY_SECONDS  # only this request tries
        try:
            async with asyncio.timeout(REDIS_TIMEOUT_SECONDS):
                await self._limiter(self._url).hit(key)
        except HTTPException:
            self._answered()
            raise
        except Exception as exc:  # pylint: disable=broad-except  # whatever is wrong with Redis
            self._failed(exc)
            return False
        self._answered()
        return True

    def _limiter(self, url: str) -> RedisSlidingWindowRateLimiter:
        if self._shared is None:  # here, not in __init__: a bad URL is one more way to be down
            self._shared = RedisSlidingWindowRateLimiter(
                url, limit=self._local.limit, window_seconds=self._local.window_seconds, namespace=self._namespace
            )
        return self._shared

    def _answered(self) -> None:
        if self._down:
            self._down = False
            log.info("Redis answers again; limiting there", extra={"limit": self._namespace})

    def _failed(self, exc: Exception) -> None:
        now = time.monotonic()
        self._down, self._retry_at = True, now + REDIS_RETRY_SECONDS
        if now - self._warned_at >= WARN_EVERY_SECONDS:
            self._warned_at = now
            # Only the type: a message can quote the URL, and that can hold a password.
            log.warning(
                "Redis unavailable; limiting in this process",
                extra={"limit": self._namespace, "error": type(exc).__name__},
            )
