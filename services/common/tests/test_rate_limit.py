"""Rate limiters allow exactly `limit` hits per window."""

import os
import uuid

import pytest
from fastapi import HTTPException

from eco_common.rate_limit import RedisSlidingWindowRateLimiter, SlidingWindowRateLimiter


async def _allowed_hits(limiter, key: str, attempts: int) -> int:
    allowed = 0
    for _ in range(attempts):
        try:
            await limiter.hit(key)
            allowed += 1
        except HTTPException as exc:
            assert exc.status_code == 429 and 59 <= int(exc.headers["Retry-After"]) <= 60
    return allowed


@pytest.mark.asyncio
async def test_in_memory_limiter_allows_exactly_limit():
    limiter = SlidingWindowRateLimiter(limit=3, window_seconds=60)
    assert await _allowed_hits(limiter, "k", 5) == 3


@pytest.mark.asyncio
@pytest.mark.skipif(not os.getenv("TEST_REDIS_URL"), reason="TEST_REDIS_URL not set")
@pytest.mark.parametrize("limit", [1, 3])
async def test_redis_limiter_allows_exactly_limit(limit):
    """Regression: the Lua script returned 0 for the last allowed hit, so only limit-1 passed."""
    limiter = RedisSlidingWindowRateLimiter(
        os.environ["TEST_REDIS_URL"], limit=limit, window_seconds=60, namespace=f"test-{uuid.uuid4()}"
    )
    try:
        assert await _allowed_hits(limiter, "k", limit + 2) == limit
    finally:
        await limiter.aclose()
