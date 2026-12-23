"""Titles and categories of the listed activities, for the community feed.

leaderboard-service's counters know activities only by id. Rather than the app asking for each
row's activity, the gateway adds ``title`` and ``category`` to ``/v1/community/activities``
(and ``/{id}``) from activity-service's public catalogue, kept here for a short while:

- one catalogue read (``GET /activities/?limit=200``, more pages only for a catalogue that big,
  at most ``ACTIVITY_NAMES_MAX`` activities) refreshes every listed activity at once, at most
  every ``ACTIVITY_NAMES_TTL_SECONDS``; never one call per row;
- an id the cache doesn't know (an activity created a moment ago) triggers one early refresh,
  but not more often than every ``MIN_REFRESH_SECONDS``; an id still unknown after a successful
  read goes into a negative set and never triggers one again until the next regular refresh
  (deactivated and deleted activities stay in the counters forever, and anyone can ask for a
  random id), so unknown ids can't make the gateway hammer the catalogue. An id that is listed
  again is found by the next regular refresh; the set is capped (``MAX_MISSING``);
- only one request reads the catalogue at a time (a lock). With names already loaded, every
  other request answers at once with the names it has (stale beats waiting); only before the
  first successful read do they wait for it, as they have nothing to show;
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
MAX_MISSING = 10_000  # ids remembered as unknown; beyond it the set starts again

Name = tuple[str, str]  # (title, category)


class ActivityNames:
    def __init__(self, client: ActivityClient) -> None:
        self._client = client
        self._names: dict[str, Name] = {}
        self._loaded_at: float | None = None  # monotonic time of the last successful read
        self._tried_at: float | None = None  # ... of the last attempt, successful or not
        # Ids asked for but not in the catalogue at the last successful read: no early refresh
        self._missing: set[str] = set()
        self._lock = asyncio.Lock()

    def _needs_refresh(self, ids: set[str], now: float) -> bool:
        settings = ConfigMapper.get()
        if self._tried_at is not None and now - self._tried_at < MIN_REFRESH_SECONDS:
            return False
        if self._loaded_at is None or now - self._loaded_at >= settings.ACTIVITY_NAMES_TTL_SECONDS:
            return True
        return bool(ids - self._names.keys() - self._missing)

    async def lookup(self, ids: set[str]) -> dict[str, Name]:
        """``(title, category)`` per id that is listed now; ids not listed are missing."""
        if ids and self._needs_refresh(ids, time.monotonic()):
            if self._lock.locked() and self._loaded_at is not None:
                pass  # someone is refreshing: answer now with what we have
            else:
                async with self._lock:
                    if self._needs_refresh(ids, time.monotonic()):  # someone may have just done it
                        await self._refresh()
                    self._remember_missing(ids)
        return {i: self._names[i] for i in ids if i in self._names}

    def _remember_missing(self, ids: set[str]) -> None:
        """After a successful read, ids it didn't have won't trigger an early refresh again."""
        if self._loaded_at is None:
            return
        missing = ids - self._names.keys()
        if len(self._missing) + len(missing) > MAX_MISSING:
            self._missing = set()
        self._missing |= missing

    async def _refresh(self) -> None:
        settings = ConfigMapper.get()
        self._tried_at = time.monotonic()
        names: dict[str, Name] = {}
        offset = 0
        try:
            while offset < settings.ACTIVITY_NAMES_MAX:
                page = await self._page(offset, min(PAGE_SIZE, settings.ACTIVITY_NAMES_MAX - offset))
                items = page.get("items", [])
                for item in items:
                    names[str(item["id"])] = (str(item["title"]), str(item["category"]))
                offset += len(items)
                if not items or offset >= int(page.get("total", 0)):
                    break
        except (HTTPException, ValueError, KeyError, TypeError) as exc:
            log.warning(
                "Activity names unavailable; keeping the last ones",
                extra={"error": type(exc).__name__, "cached": len(self._names)},
            )
            return
        self._names, self._loaded_at = names, time.monotonic()
        self._missing -= names.keys()  # listed again (reactivated): no longer missing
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
