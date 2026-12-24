"""The community goal (leaderboard-service ``GET /community/goal``), kept here for a short while.

The answer is the same for everyone (no token, no query), so one copy is kept for
``COMMUNITY_GOAL_TTL_SECONDS``, keyed on nothing but the route; losing it on a restart is fine.
A successful admin write through this gateway drops it (another gateway instance keeps its copy
until it expires). Only one request fetches at a time; with an expired copy the others answer
with it meanwhile rather than wait. A fetch that started before a write never stores its answer.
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


class GoalCache:
    def __init__(self, client: LeaderboardClient) -> None:
        self._client = client
        self._body: dict[str, Any] | None = None  # the last good answer, {"goal": ... | null}
        self._loaded_at = 0.0
        self._generation = 0  # bumped by invalidate(): older fetches don't store their answer
        self._lock = asyncio.Lock()

    def _fresh(self) -> dict[str, Any] | None:
        if self._body is not None and time.monotonic() - self._loaded_at < ConfigMapper.get().COMMUNITY_GOAL_TTL_SECONDS:
            return self._body
        return None

    def invalidate(self) -> None:
        self._body = None
        self._generation += 1

    async def get(self, timeout: float | None = None) -> dict[str, Any]:
        """The leaderboard's answer; an ``HTTPException`` (the usual mapping) when it fails."""
        body = self._fresh()
        if body is not None:
            return body
        if self._lock.locked() and self._body is not None:
            return self._body  # someone is refreshing: the expired copy beats waiting
        async with self._lock:
            return self._fresh() or await self._fetch(timeout)

    async def _fetch(self, timeout: float | None) -> dict[str, Any]:
        generation = self._generation
        response = await self._client.request("GET", "/community/goal", headers=downstream_headers(None), timeout=timeout)
        if response.status_code != status.HTTP_200_OK:
            raise upstream_error(response)
        try:
            body = response.json()
        except ValueError:
            body = None
        if not isinstance(body, dict) or "goal" not in body:
            log.warning("Community goal answer has an unknown shape")
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Upstream service error")
        if generation == self._generation:
            self._body, self._loaded_at = body, time.monotonic()
        return body
