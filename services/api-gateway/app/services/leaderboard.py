from __future__ import annotations

from typing import Any

from fastapi import Request, status

from app.config_utils import ConfigMapper
from app.services.http_client import ServiceClient, downstream_headers, upstream_error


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
