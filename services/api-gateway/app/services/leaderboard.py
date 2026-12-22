from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import HTTPException, Request, status

from app.config_utils import ConfigMapper
from app.logging_config import get_logger
from app.services.http_client import ServiceClient, downstream_headers, upstream_error

log = get_logger(__name__)


class LeaderboardClient(ServiceClient):
    def __init__(self) -> None:
        super().__init__(ConfigMapper.get().LEADERBOARD_SERVICE_URL, name="leaderboard")

    async def me(self, request: Request) -> dict[str, Any] | None:
        response = await self.request("GET", "/leaderboard/me", headers=downstream_headers(request))
        if response.status_code == status.HTTP_404_NOT_FOUND:
            return None
        if response.status_code != status.HTTP_200_OK:
            raise upstream_error(response)
        return response.json()

    async def together_today(self, request: Request, activity_id: UUID) -> dict[str, Any] | None:
        """Today's counters for one activity, with the caller's token so "others" leaves them out.
        Best effort: None when the community counters are slow or unavailable."""
        try:
            response = await self.request(
                "GET",
                f"/community/activities/{activity_id}",
                headers=downstream_headers(request),
                params={"period": "today"},
                timeout=ConfigMapper.get().TOGETHER_TIMEOUT_SECONDS,
            )
        except HTTPException:
            return None
        if response.status_code != status.HTTP_200_OK:
            log.warning("Community counters unavailable", extra={"status": response.status_code})
            return None
        return response.json()
