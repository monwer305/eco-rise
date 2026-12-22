"""Submission rate limiting helpers."""

from __future__ import annotations

from typing import Union

from eco_common.rate_limit import RedisSlidingWindowRateLimiter, SlidingWindowRateLimiter


submission_rate_limiter: Union[SlidingWindowRateLimiter, RedisSlidingWindowRateLimiter] = SlidingWindowRateLimiter(
    limit=1,
    window_seconds=60.0,
)


def configure_submission_rate_limiter(
    limit: int,
    window_seconds: float = 60.0,
    redis_url: str | None = None,
) -> None:
    """Configure submission limiter, preferring Redis when a URL is provided."""
    global submission_rate_limiter
    if redis_url:
        submission_rate_limiter = RedisSlidingWindowRateLimiter(
            redis_url,
            limit=limit,
            window_seconds=window_seconds,
            namespace="activity_submission",
        )
    else:
        submission_rate_limiter = SlidingWindowRateLimiter(limit=limit, window_seconds=window_seconds)


def get_submission_rate_limiter() -> Union[SlidingWindowRateLimiter, RedisSlidingWindowRateLimiter]:
    """The limiter configured at startup.

    Always call this instead of importing ``submission_rate_limiter`` directly: a
    ``from ... import submission_rate_limiter`` keeps the 1-per-minute default forever,
    because configure_submission_rate_limiter() rebinds the module attribute.
    """
    return submission_rate_limiter
