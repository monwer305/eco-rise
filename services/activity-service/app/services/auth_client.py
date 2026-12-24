"""HTTP client wrappers for interacting with the Auth Service."""

from __future__ import annotations

from typing import Any, Dict

import httpx
from fastapi import HTTPException, status

from eco_common.request_id import request_id_headers
from app.config_utils import ConfigMapper


class AuthServiceClient:
    """Minimal client used to validate JWTs via the Auth Service."""

    def __init__(self) -> None:
        settings = ConfigMapper.get()
        self._base_url = settings.AUTH_SERVICE_URL.rstrip("/")
        self._timeout = settings.REQUEST_TIMEOUT_SECONDS

    async def verify_token(self, token: str) -> Dict[str, Any]:
        """Call the auth service to validate token and return claims."""

        url = f"{self._base_url}/auth/verify"
        headers = {"Authorization": f"Bearer {token}", **request_id_headers()}

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            try:
                response = await client.get(url, headers=headers)
            except httpx.HTTPError as exc:  # network level
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Auth service unavailable",
                ) from exc

        if response.status_code != status.HTTP_200_OK:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authentication credentials",
            )

        payload = response.json()
        if not isinstance(payload, dict):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Auth service returned unexpected payload",
            )
        user_id = payload.get("id")
        email = payload.get("email")
        roles = payload.get("roles", [])

        if isinstance(roles, str):
            roles = [roles]

        if not user_id or not email:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Auth service returned incomplete payload",
            )

        return {
            "id": str(user_id),
            "email": str(email),
            "roles": [str(r) for r in roles],
        }


auth_client: AuthServiceClient | None = None


def get_auth_client() -> AuthServiceClient:
    """Return singleton client instance."""

    global auth_client
    if auth_client is None:
        auth_client = AuthServiceClient()
    return auth_client
