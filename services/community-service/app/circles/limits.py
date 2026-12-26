"""How often one person may try invite codes, report, and create challenges: 10 a minute each (ADR 0013).

Only to limit load: a code's 80 random bits are what stops guessing. So Redis is used when it's
there and answers, and otherwise a window in this process, which may forget people under pressure (``FallbackRateLimiter``).
"""

from __future__ import annotations

import uuid

from fastapi import HTTPException, status

from eco_common.errors import api_error
from eco_common.rate_limit import FallbackRateLimiter
from app.config_utils import ConfigMapper

LIMIT = 10
WINDOW_SECONDS = 60


class PerPerson:
    """LIMIT tries a minute per person of one kind of thing, in Redis or in this process."""

    def __init__(self, namespace: str) -> None:
        self.namespace = namespace
        self.reset()

    def reset(self) -> None:
        self._limiter: tuple[str | None, FallbackRateLimiter] | None = None

    async def check(self, user_id: uuid.UUID) -> None:
        """Count one try; a 429 once there were too many."""
        url = ConfigMapper.get().REDIS_URL
        if self._limiter is None or self._limiter[0] != url:
            limiter = FallbackRateLimiter(url, limit=LIMIT, window_seconds=WINDOW_SECONDS, namespace=self.namespace)
            self._limiter = (url, limiter)
        try:
            await self._limiter[1].hit(str(user_id))
        except HTTPException as exc:
            raise api_error(
                status.HTTP_429_TOO_MANY_REQUESTS, "rate_limited", "Too many tries. Please wait a minute",
                headers=exc.headers,
            ) from exc


codes = PerPerson("circle_codes")  # preview and join together
reports = PerPerson("circle_reports")  # its own, so reporting never uses up someone's join tries
challenges = PerPerson("circle_challenges")  # created, or tried to: each asks activity-service


def reset() -> None:
    codes.reset()
    reports.reset()
    challenges.reset()
