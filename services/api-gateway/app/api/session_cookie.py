"""Web sessions: the refresh token in an httpOnly cookie instead of the JSON body (ADR 0008).

A browser opts in per request with ``X-Session-Mode: cookie`` on login, refresh and logout.
The gateway then moves ``refresh_token`` from auth-service's response into a cookie that
JavaScript can't read, and reads it back on refresh and logout. That is transport, not
authorization: auth-service still checks every token.

CSRF: the cookie is read only by the auth session routes, only with the custom header (which
browsers can't send cross-site without a CORS preflight the gateway refuses) and only when the
request's ``Origin``, if any, is one of ``CORS_ALLOW_ORIGINS``.
"""

from __future__ import annotations

import base64
import binascii
import json
import time
from typing import Any

from fastapi import Request, Response

from eco_common.errors import api_error
from app.config_utils import ConfigMapper

SESSION_MODE_HEADER = "X-Session-Mode"
COOKIE_MODE = "cookie"
# Login, refresh and logout live under it; the browser sends the cookie nowhere else.
COOKIE_PATH = "/v1/auth"

SESSION_MODE_PARAM: dict[str, Any] = {
    "name": SESSION_MODE_HEADER,
    "in": "header",
    "required": False,
    "schema": {"type": "string", "enum": [COOKIE_MODE]},
    "description": (
        "Web apps only: `cookie` keeps the refresh token in an httpOnly cookie (`Set-Cookie`, "
        "path `/v1/auth`) instead of the JSON body, and reads it from there on refresh and "
        "logout. Send requests with credentials from an origin in the gateway's CORS list; "
        "another origin is a 403 `csrf_rejected`. Mobile apps leave it out and keep the "
        "refresh token from the body in secure storage."
    ),
}


def wants_cookie(request: Request) -> bool:
    """True when the client asked for a cookie session (``X-Session-Mode: cookie``)."""
    return (request.headers.get(SESSION_MODE_HEADER) or "").strip().lower() == COOKIE_MODE


def check_origin(request: Request) -> None:
    """Reject a cookie-mode request from an origin the gateway doesn't allow (403 ``csrf_rejected``).

    No ``Origin`` header (same-origin GETs, non-browser clients) passes: the custom header is
    what stops cross-site requests, the origin check is the second line.
    """
    origin = request.headers.get("origin")
    if origin is not None and origin not in ConfigMapper.get().CORS_ALLOW_ORIGINS:
        raise api_error(403, "csrf_rejected", "This origin may not use session cookies")


def cookie_token(request: Request) -> str | None:
    """The refresh token from the cookie. Call only after ``wants_cookie`` and ``check_origin``."""
    return request.cookies.get(ConfigMapper.get().REFRESH_COOKIE_NAME) or None


def token_max_age(token: str) -> int:
    """Seconds until the token's ``exp``, read WITHOUT verifying it (only to size the cookie;
    never trusted for anything else). Falls back to ``REFRESH_COOKIE_MAX_AGE_SECONDS``."""
    try:
        payload_part = token.split(".")[1]
        padded = payload_part + "=" * (-len(payload_part) % 4)
        exp = json.loads(base64.urlsafe_b64decode(padded))["exp"]
        return max(0, int(exp) - int(time.time()))
    except (IndexError, KeyError, TypeError, ValueError, OverflowError, binascii.Error):
        return ConfigMapper.get().REFRESH_COOKIE_MAX_AGE_SECONDS


def set_refresh_cookie(response: Response, token: str) -> None:
    settings = ConfigMapper.get()
    response.set_cookie(
        settings.REFRESH_COOKIE_NAME,
        token,
        max_age=token_max_age(token),
        path=COOKIE_PATH,
        domain=settings.REFRESH_COOKIE_DOMAIN or None,
        secure=settings.REFRESH_COOKIE_SECURE,
        httponly=True,
        samesite="strict",
    )


def clear_refresh_cookie(response: Response) -> None:
    """Expire the cookie (Max-Age=0, same name, path and domain as when it was set)."""
    settings = ConfigMapper.get()
    response.delete_cookie(
        settings.REFRESH_COOKIE_NAME,
        path=COOKIE_PATH,
        domain=settings.REFRESH_COOKIE_DOMAIN or None,
        secure=settings.REFRESH_COOKIE_SECURE,
        httponly=True,
        samesite="strict",
    )


def body_refresh_token(body: bytes) -> str | None:
    """``refresh_token`` from a JSON request body, if there is one (mobile clients)."""
    if not body:
        return None
    try:
        data = json.loads(body)
    except ValueError:
        return None
    token = data.get("refresh_token") if isinstance(data, dict) else None
    return token if isinstance(token, str) and token else None
