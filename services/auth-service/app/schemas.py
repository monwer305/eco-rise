from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.enums import UserRole, Visibility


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


class AuthRegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    display_name: str | None = None


class AuthLoginRequest(BaseModel):
    email: EmailStr
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResendVerificationRequest(BaseModel):
    email: EmailStr


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=1, max_length=4096)


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str = Field(min_length=8)


class UserProfileUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=80)
    # anonymous: counted, never named (default); public: may be shown by display name
    visibility: Visibility | None = None
    password: str | None = Field(default=None, min_length=8)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: EmailStr
    display_name: str | None = None
    visibility: Visibility = Visibility.ANONYMOUS
    email_verified: bool = False
    roles: list[UserRole] = Field(default_factory=list)
    is_active: bool
    created_at: datetime
    updated_at: datetime


class AdminCreateUserRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    roles: list[UserRole] = [UserRole.USER]
    display_name: str | None = None


class AdminRoleUpdateRequest(BaseModel):
    roles: list[UserRole] = Field(min_length=1)
