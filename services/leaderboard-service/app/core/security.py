from __future__ import annotations

from functools import lru_cache
from typing import Iterable

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

from app.config_utils import ConfigMapper
from app.logging_config import get_logger

bearer_scheme = HTTPBearer(auto_error=False)

GENERIC_AUTH_REQUIRED = "Authentication required"
GENERIC_AUTH_ERROR = "Authentication failed"
GENERIC_FORBIDDEN_ERROR = "Access denied"

log = get_logger(__name__)


@lru_cache(maxsize=1)
def _load_public_key() -> str:
    settings = ConfigMapper.get()
    with open(settings.AUTH_PUBLIC_KEY_PATH, "r", encoding="utf-8") as key_file:
        return key_file.read()


async def get_token_payload(
    request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)
) -> dict:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_REQUIRED)

    token = credentials.credentials
    try:
        payload = jwt.decode(token, _load_public_key(), algorithms=["RS256"])
    except JWTError as exc:
        log.debug("JWT decode failed", extra={"error": str(exc)})
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_ERROR)

    # auth-service signs several kinds of token with one key (access, refresh, reset,
    # verify_email). Only an access token logs someone in; the others travel in emails and links.
    if payload.get("type") != "access" or not payload.get("sub"):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_ERROR)

    return payload


async def get_optional_token_payload(
    request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)
) -> dict | None:
    """For public endpoints that read better when they know the caller: None without a token.
    A token that is sent but invalid is still a 401 (the client should refresh it)."""
    if credentials is None:
        return None
    return await get_token_payload(request, credentials)


def require_roles(*allowed_roles: str):
    async def dependency(payload: dict = Depends(get_token_payload)) -> dict:
        if not allowed_roles:
            return payload
        roles: Iterable[str] = payload.get("roles") or []
        if not any(role in allowed_roles for role in roles):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=GENERIC_FORBIDDEN_ERROR)
        return payload

    return dependency


async def require_super_admin(payload: dict = Depends(require_roles("super_admin"))) -> dict:
    return payload
