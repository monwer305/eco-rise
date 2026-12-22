from __future__ import annotations

from fastapi import status

from app.config_utils import ConfigMapper
from app.services.http_client import ServiceClient, upstream_error


class LeaderboardClient(ServiceClient):
    def __init__(self) -> None:
        settings = ConfigMapper.get()
        super().__init__(settings.LEADERBOARD_SERVICE_URL)

    async def global_leaderboard(self, limit: int | None = None, offset: int | None = None) -> dict:
        params = {}
        if limit is not None:
            params["limit"] = limit
        if offset is not None:
            params["offset"] = offset
        response = await self.request("GET", "/leaderboard/global", params=params)
        if response.status_code != status.HTTP_200_OK:
            raise upstream_error(response)
        return response.json()

    async def me(self, token: str) -> dict | None:
        response = await self.request(
            "GET",
            "/leaderboard/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        if response.status_code == status.HTTP_404_NOT_FOUND:
            return None
        if response.status_code != status.HTTP_200_OK:
            raise upstream_error(response)
        return response.json()
