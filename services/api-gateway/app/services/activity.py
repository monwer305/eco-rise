from __future__ import annotations

from typing import Any

from fastapi import Request, status

from app.config_utils import ConfigMapper
from app.services.http_client import ServiceClient, downstream_headers, upstream_error


class ActivityClient(ServiceClient):
    def __init__(self) -> None:
        super().__init__(ConfigMapper.get().ACTIVITY_SERVICE_URL, name="activity")

    async def my_stats(self, request: Request) -> dict[str, Any]:
        response = await self.request("GET", "/activities/my/stats", headers=downstream_headers(request))
        if response.status_code != status.HTTP_200_OK:
            raise upstream_error(response)
        return response.json()
