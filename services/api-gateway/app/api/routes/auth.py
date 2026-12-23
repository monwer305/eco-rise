"""Public auth endpoints, passed through to auth-service."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse

from eco_common.errors import error_body
from app.api.deps import require_bearer
from app.api.session_cookie import (
    SESSION_MODE_PARAM,
    body_refresh_token,
    check_origin,
    clear_refresh_cookie,
    cookie_token,
    set_refresh_cookie,
    wants_cookie,
)
from app.api.routes._forwarding import JSON_BODY, MULTIPART_FILE_BODY, OPTIONAL_JSON_BODY
from app.config_utils import ConfigMapper
from app.services.auth import AuthClient
from app.services.registry import get_auth_client

router = APIRouter(tags=["auth"])


@router.post("/auth/register", status_code=201, openapi_extra=JSON_BODY, summary="Create an account")
async def register(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/auth/register")


def _cookie_session(response: Response) -> Response:
    """Move ``refresh_token`` from a successful login/refresh body into the httpOnly cookie."""
    if response.status_code != 200:
        return response
    try:
        data = json.loads(response.body)
    except ValueError:
        return response
    token = data.pop("refresh_token", None) if isinstance(data, dict) else None
    if not isinstance(token, str) or not token:
        return response
    # Only what the browser needs; the refresh token never reaches JavaScript.
    result = JSONResponse({"access_token": data.get("access_token"), "token_type": data.get("token_type", "bearer")})
    set_refresh_cookie(result, token)
    return result


@router.post(
    "/auth/login",
    openapi_extra={**JSON_BODY, "parameters": [SESSION_MODE_PARAM]},
    summary="Log in, get access and refresh tokens",
    description="`{access_token, refresh_token, token_type}`. With `X-Session-Mode: cookie` (web) the "
    "refresh token is set as an httpOnly cookie instead and the body has `access_token` and `token_type` only.",
)
async def login(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    if not wants_cookie(request):
        return await auth.forward(request, "/auth/login")
    check_origin(request)
    return _cookie_session(await auth.forward(request, "/auth/login"))


@router.post(
    "/auth/refresh",
    openapi_extra={**OPTIONAL_JSON_BODY, "parameters": [SESSION_MODE_PARAM]},
    summary="Exchange a refresh token",
    description="Body `{refresh_token}`: new access and refresh tokens (the old refresh token stops working). "
    "With `X-Session-Mode: cookie` the body may be empty: the cookie's token is used (a token in the body "
    "wins) and the rotated token is set as the new cookie. A 401 leaves the cookie as it is; "
    "refresh once at a time across tabs.",
)
async def refresh(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    if not wants_cookie(request):
        return await auth.forward(request, "/auth/refresh")
    check_origin(request)
    token = body_refresh_token(await request.body()) or cookie_token(request)
    if token is None:
        return JSONResponse(error_body(401, "Authentication failed"), status_code=401)
    # A 401 leaves the cookie alone: with two tabs refreshing at once, the loser's 401 must not
    # delete the cookie the winner just rotated. Only logout clears it.
    return _cookie_session(await auth.forward(request, "/auth/refresh", json_body={"refresh_token": token}))


@router.post(
    "/auth/logout",
    status_code=204,
    openapi_extra={**OPTIONAL_JSON_BODY, "parameters": [SESSION_MODE_PARAM]},
    summary="Log out this device (`{refresh_token}`, or the cookie with `X-Session-Mode: cookie`)",
    description="Revokes that refresh token: 204, also for an unknown, invalid or already revoked token "
    "(422 only for a body without `refresh_token` in body mode; 5xx if auth-service fails). The answer "
    "clears the session cookie, except a 403 `csrf_rejected` or a 5xx. "
    "The access token stays valid until it expires (minutes): drop it.",
)
async def logout(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    if wants_cookie(request):
        check_origin(request)
        token = body_refresh_token(await request.body()) or cookie_token(request)
        if token is None:
            response = Response(status_code=204)  # nothing to revoke; still clear the cookie
        else:
            response = await auth.forward(request, "/auth/logout", json_body={"refresh_token": token})
    else:
        response = await auth.forward(request, "/auth/logout")
    clear_refresh_cookie(response)
    return response


@router.post(
    "/auth/logout-all",
    status_code=204,
    dependencies=[Depends(require_bearer)],
    summary="Log out on every device",
    description="Revokes all of the caller's refresh tokens (bearer access token) and clears this browser's "
    "session cookie. Access tokens already issued stay valid until they expire.",
)
async def logout_all(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    response = await auth.forward(request, "/auth/logout-all")
    if response.status_code == 204:
        clear_refresh_cookie(response)
    return response


@router.post("/auth/forgot-password", openapi_extra=JSON_BODY, summary="Request a password reset email")
async def forgot_password(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/auth/forgot-password")


@router.post("/auth/reset-password", openapi_extra=JSON_BODY, summary="Set a new password with a reset token")
async def reset_password(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/auth/reset-password")


@router.post(
    "/auth/verify-email",
    openapi_extra=JSON_BODY,
    summary="Confirm an email address with the token from the link (`{token}`)",
    description="Returns the profile with `email_verified: true`. 400 `invalid_verification_token` "
    "for an invalid or expired link.",
)
async def verify_email(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/auth/verify-email")


@router.post(
    "/auth/verify-email/resend",
    openapi_extra=JSON_BODY,
    summary="Send the confirmation link again (`{email}`; same answer whether or not it exists)",
)
async def resend_verification_email(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/auth/verify-email/resend")


@router.get("/users/me", dependencies=[Depends(require_bearer)], summary="Current user's profile")
async def get_me(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/users/me")


@router.patch(
    "/users/me", dependencies=[Depends(require_bearer)], openapi_extra=JSON_BODY, summary="Update profile or password"
)
async def update_me(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/users/me")


@router.delete(
    "/users/me",
    dependencies=[Depends(require_bearer)],
    status_code=202,
    openapi_extra=JSON_BODY,
    summary="Delete my account (`{password}`)",
    description="Needs the password again (wrong: the generic 401). 202: the account is gone at once; "
    "activities, points and cheers are removed within minutes.",
)
async def delete_me(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/users/me")


@router.get(
    "/users/me/settings",
    dependencies=[Depends(require_bearer)],
    summary="My settings (units, time zone, language, notifications)",
    description="Defaults filled in. Preferences only for now: nothing sends notifications yet.",
)
async def get_my_settings(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/users/me/settings")


@router.patch(
    "/users/me/settings",
    dependencies=[Depends(require_bearer)],
    openapi_extra=JSON_BODY,
    summary="Change some settings",
    description="Partial: only the keys sent change (nested `notifications` too); `null` resets one to its "
    "default; unknown keys or invalid values (e.g. a time zone that isn't an IANA name) are 422. "
    "Returns the full settings.",
)
async def update_my_settings(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/users/me/settings")


# auth-service's deliberate "pictures unavailable, try later" answers, passed through as they are
# (any other 5xx is the usual 502).
AVATAR_503_CODES = frozenset({"avatars_unavailable", "avatars_busy"})


def _too_large() -> HTTPException:
    return HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="The picture is too large")


@router.put(
    "/users/me/avatar",
    dependencies=[Depends(require_bearer)],
    openapi_extra=MULTIPART_FILE_BODY,
    summary="Set my profile picture (multipart `file`: JPEG, PNG or WebP, at most 2 MB)",
    description="Stored re-encoded as a 256x256 WebP without metadata; returns the profile with `avatar_url`. "
    "413 too large, 415 not JPEG/PNG/WebP (by its bytes) or not multipart, 422 unreadable, too many "
    "pixels or a malformed body, 429 too many uploads (Retry-After), 503 `avatars_busy` (Retry-After) or "
    "`avatars_unavailable` (picture storage down). Others see the picture only if you are public.",
)
async def put_my_avatar(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    # Read here, not by forward(): a huge upload is refused as it arrives, before auth sees it.
    limit = ConfigMapper.get().AVATAR_UPLOAD_MAX_BYTES
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise _too_large()
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > limit:
            raise _too_large()
    return await auth.forward(request, "/users/me/avatar", content=bytes(body), pass_through_503=AVATAR_503_CODES)


@router.delete(
    "/users/me/avatar",
    dependencies=[Depends(require_bearer)],
    status_code=204,
    summary="Remove my profile picture",
    description="204, also when there is none. 503 if picture storage is unavailable.",
)
async def delete_my_avatar(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/users/me/avatar", pass_through_503=AVATAR_503_CODES)
