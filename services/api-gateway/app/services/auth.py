from __future__ import annotations

from typing import Any

from fastapi import Request, status

from app.config_utils import ConfigMapper
from app.services.http_client import ServiceClient, downstream_headers, upstream_error


class AuthClient(ServiceClient):
    def __init__(self) -> None:
        super().__init__(ConfigMapper.get().AUTH_SERVICE_URL, name="auth")

    async def verify(self, request: Request) -> dict[str, Any]:
        """The caller's profile; raises the downstream 401 for a bad token."""
        response = await self.request("GET", "/auth/verify", headers=downstream_headers(request))
        if response.status_code != status.HTTP_200_OK:
            raise upstream_error(response)
        return response.json()
