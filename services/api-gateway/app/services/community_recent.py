"""Recent activity on Together (leaderboard-service ``GET /community/recent``), kept for a short while.

The answer is the same for everyone (no token), so one copy is kept: the longest list
(``MAX_LIMIT`` groups), read once and sliced per ``limit``. The service returns the first
``limit`` groups of that same ordered list, so a slice is exactly its answer for ``limit``.
Kept ``COMMUNITY_RECENT_TTL_SECONDS``; losing it on a restart is fine. Only one request fetches at
a time; with an expired copy the others answer with it meanwhile rather than wait. Failures are
never stored. Titles and categories are added per request from ``ActivityNames``, not stored
here, so names that were unavailable don't stick for the whole TTL.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from fastapi import HTTPException, status

from app.config_utils import ConfigMapper
from app.logging_config import get_gateway_logger
from app.services.http_client import downstream_headers, upstream_error
from app.services.leaderboard import LeaderboardClient

log = get_gateway_logger(__name__)

DEFAULT_LIMIT = 10
MAX_LIMIT = 20  # leaderboard-service's own limits (app/services/recent.py)


class RecentCache:
    def __init__(self, client: LeaderboardClient) -> None:
        self._client = client
        self._items: list[dict[str, Any]] | None = None  # the last good list, up to MAX_LIMIT groups
        self._loaded_at = 0.0
        self._lock = asyncio.Lock()

    def _fresh(self) -> list[dict[str, Any]] | None:
        ttl = ConfigMapper.get().COMMUNITY_RECENT_TTL_SECONDS
        if self._items is not None and time.monotonic() - self._loaded_at < ttl:
            return self._items
        return None

    async def get(self, limit: int) -> list[dict[str, Any]]:
        """The first ``limit`` groups, as copies; an ``HTTPException`` (the usual mapping) on failure."""
        items = self._fresh()
        if items is None:
            if self._lock.locked() and self._items is not None:
                items = self._items  # someone is refreshing: the expired copy beats waiting
            else:
                async with self._lock:
                    items = self._fresh() or await self._fetch()
        return [dict(item) for item in items[:limit]]

    async def _fetch(self) -> list[dict[str, Any]]:
        response = await self._client.request(
            "GET", "/community/recent", headers=downstream_headers(None), params={"limit": MAX_LIMIT}
        )
        if response.status_code != status.HTTP_200_OK:
            raise upstream_error(response)
        try:
            items = response.json()["items"]
            valid = isinstance(items, list) and all(isinstance(i, dict) and "activity_id" in i for i in items)
        except (ValueError, KeyError, TypeError):
            valid = False
        if not valid:
            log.warning("Recent activity answer has an unknown shape")
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Upstream service error")
        self._items, self._loaded_at = items, time.monotonic()
        return items
