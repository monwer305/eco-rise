"""Titles and categories of the listed activities, for the community feed.

leaderboard-service's counters know activities only by id. Rather than the app asking for each
row's activity, the gateway adds ``title`` and ``category`` to ``/v1/community/activities``
(and ``/{id}``) from activity-service's public catalogue, kept here for a short while:

- one catalogue read (``GET /activities/?limit=200``, more pages only for a catalogue that big,
  at most ``ACTIVITY_NAMES_MAX`` activities) refreshes every listed activity at once, at most
  every ``ACTIVITY_NAMES_TTL_SECONDS``; never one call per row;
- an id the cache doesn't know (an activity created a moment ago) triggers one early refresh,
  but not more often than every ``MIN_REFRESH_SECONDS``, so unknown ids can't make the gateway
  hammer the catalogue;
- concurrent requests wait for the same refresh (a lock), they don't each start one;
- if the catalogue can't be read, the last names are kept (stale beats nothing), and the next
  try waits ``MIN_REFRESH_SECONDS``; with nothing loaded yet, names are just null. The feed
  itself never fails because of names.

Only active activities are in the catalogue, so a deactivated or deleted one has no name:
null means "no longer listed" (or, rarely, names unavailable).
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from fastapi import HTTPException, status

from app.config_utils import ConfigMapper
from app.logging_config import get_gateway_logger
from app.services.activity import ActivityClient
from app.services.http_client import downstream_headers

log = get_gateway_logger(__name__)

PAGE_SIZE = 200  # the catalogue's largest page (eco_common.pagination.MAX_LIMIT)
MIN_REFRESH_SECONDS = 5.0

Name = tuple[str, str]  # (title, category)


class ActivityNames:
    def __init__(self, client: ActivityClient) -> None:
        self._client = client
        self._names: dict[str, Name] = {}
        self._loaded_at: float | None = None  # monotonic time of the last successful read
        self._tried_at: float | None = None  # ... of the last attempt, successful or not
        self._lock = asyncio.Lock()

    def _needs_refresh(self, ids: set[str], now: float) -> bool:
        settings = ConfigMapper.get()
        if self._tried_at is not None and now - self._tried_at < MIN_REFRESH_SECONDS:
            return False
        if self._loaded_at is None or now - self._loaded_at >= settings.ACTIVITY_NAMES_TTL_SECONDS:
            return True
        return not ids <= self._names.keys()

    async def lookup(self, ids: set[str]) -> dict[str, Name]:
        """``(title, category)`` per id that is listed now; ids not listed are missing."""
        if ids and self._needs_refresh(ids, time.monotonic()):
            async with self._lock:
                if self._needs_refresh(ids, time.monotonic()):  # someone else may have just done it
                    await self._refresh()
        return {i: self._names[i] for i in ids if i in self._names}

    async def _refresh(self) -> None:
        settings = ConfigMapper.get()
        self._tried_at = time.monotonic()
        names: dict[str, Name] = {}
        offset = 0
        try:
            while offset < settings.ACTIVITY_NAMES_MAX:
                page = await self._page(offset, min(PAGE_SIZE, settings.ACTIVITY_NAMES_MAX - offset))
                for item in page.get("items", []):
                    names[str(item["id"])] = (str(item["title"]), str(item["category"]))
                offset += PAGE_SIZE
                if offset >= int(page.get("total", 0)):
                    break
        except (HTTPException, ValueError, KeyError, TypeError) as exc:
            log.warning(
                "Activity names unavailable; keeping the last ones",
                extra={"error": type(exc).__name__, "cached": len(self._names)},
            )
            return
        self._names, self._loaded_at = names, time.monotonic()
        log.debug("Activity names refreshed", extra={"count": len(names)})

    async def _page(self, offset: int, limit: int) -> dict[str, Any]:
        response = await self._client.request(
            "GET",
            "/activities/",
            headers=downstream_headers(None),
            params={"limit": limit, "offset": offset},
            timeout=ConfigMapper.get().ACTIVITY_NAMES_TIMEOUT_SECONDS,
        )
        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(status_code=response.status_code)
        body = response.json()
        if not isinstance(body, dict):
            raise TypeError("catalogue page is not an object")
        return body

    def add_names(self, item: dict[str, Any], names: dict[str, Name]) -> None:
        """Set ``title`` and ``category`` on one community item (null when not listed)."""
        title, category = names.get(str(item.get("activity_id")), (None, None))
        item["title"], item["category"] = title, category
