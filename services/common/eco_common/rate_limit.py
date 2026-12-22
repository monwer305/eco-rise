"""Shared rate limiting utilities."""

from __future__ import annotations

import asyncio
import time
import uuid
from collections import defaultdict, deque
from typing import Deque, Dict

from fastapi import HTTPException, status
from redis.asyncio import Redis


class SlidingWindowRateLimiter:
    def __init__(self, limit: int, window_seconds: float) -> None:
        self.limit = max(limit, 1)
        self.window_seconds = window_seconds
        self._requests: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()

    async def hit(self, key: str) -> None:
        now = time.monotonic()
        window_start = now - self.window_seconds
        async with self._lock:
            entries = self._requests[key]
            while entries and entries[0] < window_start:
                entries.popleft()
            if len(entries) >= self.limit:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Rate limit exceeded. Please try again later.",
                )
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
        # 3. If limit reached, return -1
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
            return -1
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
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please try again later.",
            )

    async def aclose(self) -> None:
        await self._client.close()

    def configure(self, limit: int, window_seconds: float | None = None) -> None:
        self.limit = max(limit, 1)
        if window_seconds is not None and window_seconds > 0:
            self.window_seconds = window_seconds
