from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from eco_common.names import visible_name

from app.enums import UserRole, Visibility
from app.user_settings import UserSettings


def _blank_or_visible(value: str) -> str:
    return visible_name(value) if value else value  # "": no name


# What people type. Answers use plain str: an account may have a name from before the rule. Register
# takes what the column holds, as it always has; a profile update less.
_Typed = AfterValidator(_blank_or_visible)
NewDisplayName = Annotated[str, StringConstraints(strip_whitespace=True, max_length=255), _Typed]
ChangedDisplayName = Annotated[str, StringConstraints(strip_whitespace=True, max_length=80), _Typed]


class MessageResponse(BaseModel):
    message: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str | None = None
    token_type: str = "bearer"


class TokenPayload(BaseModel):
    sub: UUID
    email: EmailStr
    type: str
    roles: list[UserRole]|None = None
    jti: str | None = None
    iat: int | None = None
    exp: int | None = None


# New passwords: no length in the schema; the policy (settings) decides, 400 weak_password.
class AuthRegisterRequest(BaseModel):
    email: EmailStr
    password: str
    display_name: NewDisplayName | None = None


class AuthLoginRequest(BaseModel):
    email: EmailStr
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class LogoutRequest(BaseModel):
    refresh_token: str = Field(max_length=8192)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResendVerificationRequest(BaseModel):
    email: EmailStr


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=1, max_length=4096)


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str


class UserProfileUpdate(BaseModel):
    display_name: ChangedDisplayName | None = None  # "" clears it
    # anonymous: counted, never named (default); public: may be shown by display name
    visibility: Visibility | None = None
    password: str | None = None
    current_password: str | None = None  # needed with ``password``; ignored without it


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    display_name: str | None = None
    visibility: Visibility = Visibility.ANONYMOUS
    email_verified: bool = False
    roles: list[UserRole] = Field(default_factory=list)
    avatar_url: str | None = Field(default=None, description="Profile picture (256x256 WebP), if any")
    is_active: bool
    created_at: datetime
    updated_at: datetime


class MeOut(UserOut):
    """The caller's own profile (``GET /users/me``): with their settings."""

    settings: UserSettings


class AdminCreateUserRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    roles: list[UserRole] = [UserRole.USER]
    display_name: str | None = None


class AdminRoleUpdateRequest(BaseModel):
    roles: list[UserRole] = Field(min_length=1)


class AccountDeletionRequest(BaseModel):
    """Deleting the account needs the password again, so a stolen session alone can't do it."""

    password: str = Field(min_length=1, max_length=1024)


class AuditEventExport(BaseModel):
    """One security event about the person (failed logins, password resets)."""

    model_config = ConfigDict(from_attributes=True)

    event_type: str
    success: bool
    ip_address: str | None = None
    user_agent: str | None = None
    details: dict | None = None
    created_at: datetime


class ProfileExport(BaseModel):
    """Everything auth-service keeps about a person (never password or token hashes)."""

    id: UUID
    email: EmailStr
    display_name: str | None = None
    visibility: Visibility
    role: UserRole
    email_verified: bool
    avatar_url: str | None = None
    settings: UserSettings
    created_at: datetime
    updated_at: datetime
    audit_events: list[AuditEventExport] = Field(default_factory=list)


class PasswordPolicy(BaseModel):
    """What a new password must have (GET /auth/password-policy)."""

    min_length: int
    max_bytes: int
    requires: list[Literal["upper", "lower", "digit", "symbol"]]
