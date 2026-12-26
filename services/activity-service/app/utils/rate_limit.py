"""Submission rate limiting helpers."""

from __future__ import annotations

from eco_common.rate_limit import FallbackRateLimiter

NAMESPACE = "activity_submission"

submission_rate_limiter = FallbackRateLimiter(None, limit=1, window_seconds=60.0, namespace=NAMESPACE)


def configure_submission_rate_limiter(
    limit: int,
    window_seconds: float = 60.0,
    redis_url: str | None = None,
) -> None:
    """Configure the submission limiter: in Redis when a URL is given and it answers, else in this process."""
    global submission_rate_limiter
    submission_rate_limiter = FallbackRateLimiter(
        redis_url, limit=limit, window_seconds=window_seconds, namespace=NAMESPACE
    )


def get_submission_rate_limiter() -> FallbackRateLimiter:
    """The limiter configured at startup.

    Always call this instead of importing ``submission_rate_limiter`` directly: a
    ``from ... import submission_rate_limiter`` keeps the 1-per-minute default forever,
    because configure_submission_rate_limiter() rebinds the module attribute.
    """
    return submission_rate_limiter
