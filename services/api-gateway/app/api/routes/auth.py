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
from app.api.routes._forwarding import MULTIPART_FILE_BODY
from app.api.schemas import RATE_LIMITED, RETRY_AFTER, UNAUTHORIZED, VALIDATION, error, json_body, responses
from app.api.schemas.auth import (
    AccountDeletionRequest,
    ForgotPasswordRequest,
    LoginRequest,
    LogoutRequest,
    MyProfile,
    PasswordPolicy,
    ProfileUpdate,
    RefreshRequest,
    RegisterRequest,
    ResendVerificationRequest,
    ResetPasswordRequest,
    TokenPair,
    User,
    UserSettings,
    UserSettingsPatch,
    VerifyEmailRequest,
)
from app.api.schemas.common import Message
from app.config_utils import ConfigMapper
from app.services.auth import AuthClient
from app.services.registry import get_auth_client

router = APIRouter(tags=["auth"])

SET_COOKIE = {
    "Set-Cookie": {
        "description": "With `X-Session-Mode: cookie`: the httpOnly refresh cookie (`ecorise_refresh`, path `/v1/auth`)",
        "schema": {"type": "string"},
    }
}
CSRF = {403: error("`csrf_rejected`: with `X-Session-Mode: cookie`, from an origin not in the CORS list")}
GENERIC_400 = {400: error("The request can't be done (`bad_request`); deliberately unspecific")}
WEAK_PASSWORD = (
    "`weak_password`: the password misses some rules of `GET /v1/auth/password-policy`; the message "
    "lists them"
)


@router.post(
    "/auth/register",
    status_code=201,
    openapi_extra=json_body(RegisterRequest),
    responses=responses(
        201,
        User,
        "The new account (not yet confirmed: a link is emailed)",
        {
            400: error(
                f"{WEAK_PASSWORD}; or `bad_request`: the request can't be done (deliberately unspecific)"
            ),
            409: error("`conflict`: the email can't be used (deliberately unspecific)"),
            **VALIDATION,
            **RATE_LIMITED,
        },
    ),
    summary="Create an account",
)
async def register(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/auth/register")


@router.get(
    "/auth/password-policy",
    responses=responses(200, PasswordPolicy, "What a new password must have", {}),
    summary="The password rules (public)",
    description="Exactly what register, reset-password and PATCH /v1/users/me check; a refused "
    "password is 400 `weak_password`, its message listing the rules it misses.",
)
async def password_policy(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/auth/password-policy")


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
    openapi_extra={**json_body(LoginRequest), "parameters": [SESSION_MODE_PARAM]},
    responses=responses(
        200,
        TokenPair,
        "Tokens (web, `X-Session-Mode: cookie`: without `refresh_token`, set as a cookie)",
        {
            401: error("Wrong email or password (`unauthorized`; the same answer for both)"),
            403: error("`email_not_verified` (confirm the email first) or `csrf_rejected`"),
            **VALIDATION,
            **RATE_LIMITED,
        },
        headers=SET_COOKIE,
    ),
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
    openapi_extra={**json_body(RefreshRequest, required=False), "parameters": [SESSION_MODE_PARAM]},
    responses=responses(
        200,
        TokenPair,
        "New tokens (web, `X-Session-Mode: cookie`: without `refresh_token`, set as a cookie)",
        {
            401: error("Invalid, expired, revoked or already used refresh token, or no cookie (`unauthorized`)"),
            **CSRF,
            **VALIDATION,
        },
        headers=SET_COOKIE,
    ),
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
    openapi_extra={**json_body(LogoutRequest, required=False), "parameters": [SESSION_MODE_PARAM]},
    responses=responses(
        204,
        None,
        "Logged out (also for an unknown, invalid or revoked token); the cookie is cleared",
        {**CSRF, **VALIDATION},
        headers=SET_COOKIE,
    ),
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
    responses=responses(204, None, "Every refresh token revoked; the cookie is cleared", UNAUTHORIZED, headers=SET_COOKIE),
    summary="Log out on every device",
    description="Revokes all of the caller's refresh tokens (bearer access token) and clears this browser's "
    "session cookie. Access tokens already issued stay valid until they expire.",
)
async def logout_all(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    response = await auth.forward(request, "/auth/logout-all")
    if response.status_code == 204:
        clear_refresh_cookie(response)
    return response


@router.post(
    "/auth/forgot-password",
    openapi_extra=json_body(ForgotPasswordRequest),
    responses=responses(200, Message, "The same answer whether or not the account exists", {**VALIDATION, **RATE_LIMITED}),
    summary="Request a password reset email",
)
async def forgot_password(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/auth/forgot-password")


@router.post(
    "/auth/reset-password",
    openapi_extra=json_body(ResetPasswordRequest),
    responses=responses(
        200,
        Message,
        "Password changed; every refresh token of the account is revoked (access tokens stay "
        "valid until they expire)",
        {
            400: error(
                "`bad_request`: any bad token: invalid, expired, already used (a link works once, "
                "and only until the password changes) or for an account that no longer exists. "
                f"Or {WEAK_PASSWORD} (checked first)"
            ),
            **VALIDATION,
        },
    ),
    summary="Set a new password with a reset token",
)
async def reset_password(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/auth/reset-password")


@router.post(
    "/auth/verify-email",
    openapi_extra=json_body(VerifyEmailRequest),
    responses=responses(
        200,
        User,
        "The profile, with `email_verified: true`",
        {400: error("`invalid_verification_token`: invalid or expired link"), **VALIDATION},
    ),
    summary="Confirm an email address with the token from the link (`{token}`)",
    description="Returns the profile with `email_verified: true`. 400 `invalid_verification_token` "
    "for an invalid or expired link.",
)
async def verify_email(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/auth/verify-email")


@router.post(
    "/auth/verify-email/resend",
    openapi_extra=json_body(ResendVerificationRequest),
    responses=responses(200, Message, "The same answer whether or not it exists", {**VALIDATION, **RATE_LIMITED}),
    summary="Send the confirmation link again (`{email}`; same answer whether or not it exists)",
)
async def resend_verification_email(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/auth/verify-email/resend")


@router.get(
    "/users/me",
    dependencies=[Depends(require_bearer)],
    responses=responses(200, MyProfile, "The caller's profile and settings", UNAUTHORIZED),
    summary="Current user's profile",
)
async def get_me(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/users/me")


@router.patch(
    "/users/me",
    dependencies=[Depends(require_bearer)],
    openapi_extra=json_body(ProfileUpdate),
    responses=responses(
        200,
        Message,
        "`Profile updated` (read the profile again for the new values)",
        {
            **UNAUTHORIZED,
            400: error(f"{WEAK_PASSWORD}; or `current_password_required`: `password` without `current_password`"),
            403: error("`current_password_wrong`: `current_password` isn't the account's password"),
            **VALIDATION,
            **RATE_LIMITED,
        },
    ),
    summary="Update profile or password",
    description="A new `password` needs `current_password`; if that is refused, nothing in the request "
    "is changed. A password change revokes every refresh token of the account, the caller's too: "
    "each device logs in again. Access tokens stay valid until they expire.",
)
async def update_me(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/users/me")


@router.delete(
    "/users/me",
    dependencies=[Depends(require_bearer)],
    status_code=202,
    openapi_extra=json_body(AccountDeletionRequest),
    responses=responses(
        202,
        Message,
        "The account is gone; activities, points and cheers are removed within minutes",
        {
            **UNAUTHORIZED,
            409: error(
                "The caller is the only active super admin (`last_super_admin`): make someone "
                "else a super admin first"
            ),
            **VALIDATION,
            **RATE_LIMITED,
        },
    ),
    summary="Delete my account (`{password}`)",
    description="Needs the password again (wrong: the generic 401). 202: the account is gone at once; "
    "activities, points and cheers are removed within minutes.",
)
async def delete_me(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/users/me")


@router.get(
    "/users/me/settings",
    dependencies=[Depends(require_bearer)],
    responses=responses(200, UserSettings, "The full settings, defaults filled in", UNAUTHORIZED),
    summary="My settings (units, time zone, language, notifications)",
    description="Defaults filled in. Preferences only for now: nothing sends notifications yet.",
)
async def get_my_settings(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/users/me/settings")


@router.patch(
    "/users/me/settings",
    dependencies=[Depends(require_bearer)],
    openapi_extra=json_body(UserSettingsPatch),
    responses=responses(200, UserSettings, "The full settings after the change", {**UNAUTHORIZED, **VALIDATION}),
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
    responses=responses(
        200,
        MyProfile,
        "The profile, with the new `avatar_url`",
        {
            **UNAUTHORIZED,
            413: error("`payload_too_large`: over 2 MB"),
            415: error("`unsupported_media_type`: not JPEG, PNG or WebP (by its bytes), or not multipart"),
            422: error("`invalid_image` (unreadable, too many pixels) or `validation_error` (malformed body)"),
            429: error("`rate_limited`: too many uploads (10 an hour)", headers=RETRY_AFTER),
            503: error(
                "`avatars_busy` (too many pictures being processed; Retry-After) or `avatars_unavailable` "
                "(picture storage down); any other 503 is the gateway's `service_unavailable`",
                headers=RETRY_AFTER,
            ),
        },
    ),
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
    responses=responses(
        204,
        None,
        "Removed (also when there was none)",
        {**UNAUTHORIZED, 503: error("`avatars_unavailable`: picture storage is down; try later")},
    ),
    summary="Remove my profile picture",
    description="204, also when there is none. 503 if picture storage is unavailable.",
)
async def delete_my_avatar(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/users/me/avatar", pass_through_503=AVATAR_503_CODES)
