"""Recent activity on Together (leaderboard-service ``GET /community/recent``), kept for a short while.

The answer is the same for everyone (no token), so one copy is kept: the longest list
(``MAX_LIMIT`` groups), read once and sliced per ``limit``. The service returns the first
``limit`` groups of that same ordered list, so a slice is exactly its answer for ``limit``.
Kept ``COMMUNITY_RECENT_TTL_SECONDS``; losing it on a restart is fine. Only one request fetches at
a time; with an expired copy the others answer with it meanwhile rather than wait. A failure is
never stored as an answer, but it is remembered for ``FAILURE_HOLD_SECONDS``: meanwhile requests
get the expired copy if there is one, else the same error, so an outage costs one upstream call
per hold rather than one per queued request.

Each group is rebuilt from its named fields only (``activity_id``, ``people``, ``window``), each
checked: a field leaderboard-service adds later never reaches the public API without a decision.
Titles and categories are added per request from ``ActivityNames``, not stored here, so names
that were unavailable don't stick for the whole TTL.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status

from app.config_utils import ConfigMapper
from app.logging_config import get_gateway_logger
from app.services.http_client import downstream_headers, upstream_error
from app.services.leaderboard import LeaderboardClient

log = get_gateway_logger(__name__)

DEFAULT_LIMIT = 10
MAX_LIMIT = 20  # leaderboard-service's own limits (app/services/recent.py)
WINDOWS = ("last_hour", "earlier")
FAILURE_HOLD_SECONDS = 2.0


def _group(item: Any) -> dict[str, Any]:
    """The named fields of one upstream group, checked; ``ValueError`` when one is wrong."""
    people, window = item["people"], item["window"]
    if not isinstance(people, int) or isinstance(people, bool) or people < 0 or window not in WINDOWS:
        raise ValueError("bad group")
    return {"activity_id": str(UUID(str(item["activity_id"]))), "people": people, "window": window}


class RecentCache:
    def __init__(self, client: LeaderboardClient) -> None:
        self._client = client
        self._items: list[dict[str, Any]] | None = None  # the last good list, up to MAX_LIMIT groups
        self._loaded_at = 0.0
        self._failure: tuple[float, HTTPException] | None = None  # (monotonic time, error) of the last fetch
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
                    items = self._fresh() or self._after_failure() or await self._fetch()
        return [dict(item) for item in items[:limit]]

    def _after_failure(self) -> list[dict[str, Any]] | None:
        """Within FAILURE_HOLD_SECONDS of a failed fetch: the expired copy, else that error again."""
        if self._failure is None or time.monotonic() - self._failure[0] >= FAILURE_HOLD_SECONDS:
            return None
        if self._items is not None:
            return self._items
        error = self._failure[1]
        raise HTTPException(status_code=error.status_code, detail=error.detail, headers=error.headers)

    async def _fetch(self) -> list[dict[str, Any]]:
        try:
            items = await self._read()
        except HTTPException as exc:
            self._failure = (time.monotonic(), exc)
            raise
        self._items, self._loaded_at, self._failure = items, time.monotonic(), None
        return items

    async def _read(self) -> list[dict[str, Any]]:
        response = await self._client.request(
            "GET", "/community/recent", headers=downstream_headers(None), params={"limit": MAX_LIMIT}
        )
        if response.status_code != status.HTTP_200_OK:
            raise upstream_error(response)
        try:
            items = response.json()["items"]
            if not isinstance(items, list):
                raise TypeError("items is not a list")
            return [_group(item) for item in items]
        except (ValueError, KeyError, TypeError) as exc:
            log.warning("Recent activity answer has an unknown shape", extra={"error": type(exc).__name__})
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Upstream service error") from exc
