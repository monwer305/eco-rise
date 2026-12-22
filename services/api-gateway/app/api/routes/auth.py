"""Public auth endpoints, passed through to auth-service."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import require_bearer
from app.api.routes._forwarding import JSON_BODY
from app.services.auth import AuthClient
from app.services.registry import get_auth_client

router = APIRouter(tags=["auth"])


@router.post("/auth/register", status_code=201, openapi_extra=JSON_BODY, summary="Create an account")
async def register(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/auth/register")


@router.post("/auth/login", openapi_extra=JSON_BODY, summary="Log in, get access and refresh tokens")
async def login(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/auth/login")


@router.post("/auth/refresh", openapi_extra=JSON_BODY, summary="Exchange a refresh token")
async def refresh(request: Request, auth: AuthClient = Depends(get_auth_client)) -> Response:
    return await auth.forward(request, "/auth/refresh")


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
