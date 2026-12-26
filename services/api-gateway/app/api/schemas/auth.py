"""Auth, profile, settings and user admin bodies (mirror auth-service's ``app/schemas.py`` and
``app/user_settings.py``)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from eco_common.pagination import Page

# Same values as eco_common.enums, with descriptions for the public spec (a test checks they match).
from app.api.schemas.common import Email, UserRole, Visibility

Units = Literal["metric", "imperial"]
Language = Literal["en"]

# --- requests ---


_DISPLAY_NAME = (
    "Trimmed, with something visible and no control or format characters (emoji and joiners are fine), else a 422"
)


class RegisterRequest(BaseModel):
    """A new account; a confirmation link is emailed."""

    email: Email
    password: str = Field(description="Checked by the password policy (`GET /v1/auth/password-policy`): 400 `weak_password`")
    display_name: str | None = Field(default=None, description=f"At most 255 characters. {_DISPLAY_NAME}")


class LoginRequest(BaseModel):
    email: Email
    password: str


_SESSION_TOKEN = (
    "Required in body mode (a 422 without it); leave it out in cookie mode (`X-Session-Mode: cookie`), "
    "where the cookie's token is used. One sent in cookie mode wins over the cookie"
)


class RefreshRequest(BaseModel):
    """The refresh token to exchange. Web apps (`X-Session-Mode: cookie`) send `{}` or no body."""

    refresh_token: str | None = Field(default=None, description=_SESSION_TOKEN)


class LogoutRequest(BaseModel):
    """The refresh token to revoke. Web apps (`X-Session-Mode: cookie`) send `{}` or no body."""

    refresh_token: str | None = Field(default=None, max_length=8192, description=_SESSION_TOKEN)


class ForgotPasswordRequest(BaseModel):
    email: Email


class PasswordPolicy(BaseModel):
    """What a new password must have. A symbol is any character but a letter or a number (a space
    too); letters and numbers are Unicode-aware."""

    min_length: int = Field(description="Characters at least (never below 8)")
    max_bytes: int = Field(
        description="UTF-8 bytes at most (bcrypt's limit, 72): 72 letters or digits, fewer with accents or emoji"
    )
    requires: list[Literal["upper", "lower", "digit", "symbol"]] = Field(
        description="Each needs at least one such character"
    )


class ResetPasswordRequest(BaseModel):
    token: str = Field(description="From the reset email")
    new_password: str = Field(description="Checked by the password policy (`GET /v1/auth/password-policy`): 400 `weak_password`")


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=1, max_length=4096, description="From the confirmation link")


class ResendVerificationRequest(BaseModel):
    email: Email


class ProfileUpdate(BaseModel):
    """Only the fields sent change."""

    display_name: str | None = Field(default=None, max_length=80, description=f"{_DISPLAY_NAME}; `\"\"` clears it")
    visibility: Visibility | None = Field(
        default=None, description="`anonymous`: counted, never named (default); `public`: may be shown by name"
    )
    password: str | None = Field(
        default=None,
        description="A new password, checked by the password policy: 400 `weak_password`. Needs `current_password`",
    )
    current_password: str | None = Field(
        default=None,
        description="The password as it is now; needed with `password` (400 `current_password_required`, "
        "403 `current_password_wrong`), ignored without it",
    )


class AccountDeletionRequest(BaseModel):
    """The password again, so a stolen session alone can't delete the account."""

    password: str = Field(min_length=1, max_length=1024)


class NotificationSettingsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cheers: bool | None = None
    milestones: bool | None = None
    weekly_story: bool | None = None
    product_email: bool | None = None


class UserSettingsPatch(BaseModel):
    """A partial change: only the keys sent change (nested `notifications` too); `null` resets one
    to its default. Booleans must be `true`/`false`; unknown keys are a 422."""

    model_config = ConfigDict(extra="forbid")

    units: Units | None = None
    time_zone: str | None = Field(default=None, max_length=64, description="IANA name, e.g. Europe/Berlin")
    language: Language | None = None
    notifications: NotificationSettingsPatch | None = None


class RoleUpdate(BaseModel):
    roles: list[UserRole] = Field(min_length=1)


# --- responses ---


class TokenPair(BaseModel):
    """Login and refresh. With `X-Session-Mode: cookie` (web) there is no `refresh_token`: it is
    set as an httpOnly cookie instead."""

    access_token: str = Field(description="Short-lived (15 min); keep it in memory")
    refresh_token: str | None = Field(
        default=None, description="Rotated on every refresh; mobile apps keep it in secure storage"
    )
    token_type: str = Field(description="`bearer`")


class User(BaseModel):
    """A person's account."""

    id: UUID
    email: Email
    display_name: str | None
    visibility: Visibility
    email_verified: bool
    roles: list[UserRole]
    avatar_url: str | None = Field(description="Profile picture (256x256 WebP), if any")
    is_active: bool
    created_at: datetime
    updated_at: datetime


class NotificationSettings(BaseModel):
    cheers: bool = Field(description="Someone cheered something you did")
    milestones: bool = Field(description="Your own milestones")
    weekly_story: bool = Field(description="The weekly story of what everyone did")
    product_email: bool = Field(description="Product news by email (opt-in)")


class UserSettings(BaseModel):
    """The full settings, defaults filled in."""

    units: Units
    time_zone: str = Field(max_length=64, description="IANA name, e.g. Europe/Berlin")
    language: Language
    notifications: NotificationSettings


class MyProfile(User):
    """The caller's own profile, with their settings."""

    settings: UserSettings


class UserPage(Page[User]):
    """A page of users."""


class AuditEventExport(BaseModel):
    """One security event about the person (failed logins, password resets)."""

    event_type: str
    success: bool
    ip_address: str | None
    user_agent: str | None
    details: dict[str, Any] | None
    created_at: datetime


class ProfileExport(BaseModel):
    """The account: everything kept about it (never the password or tokens)."""

    id: UUID
    email: Email
    display_name: str | None
    visibility: Visibility
    role: UserRole
    email_verified: bool
    avatar_url: str | None
    settings: UserSettings
    created_at: datetime
    updated_at: datetime
    audit_events: list[AuditEventExport]
