"""Security helpers for JWT validation and role enforcement."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from fastapi import Depends, HTTPException, Request, status

from app.services.auth_client import get_auth_client
from eco_common.enums import UserRole

GENERIC_AUTH_REQUIRED = "Authentication required"
GENERIC_AUTH_ERROR = "Authentication failed"
GENERIC_FORBIDDEN_ERROR = "Access denied"


@dataclass
class AuthenticatedUser:
    id: str
    email: str
    roles: list[UserRole]


async def get_current_user(request: Request) -> AuthenticatedUser:
    """Resolve user from Authorization header via Auth Service."""

    authorization = request.headers.get("Authorization")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=GENERIC_AUTH_REQUIRED,
        )

    token = authorization.split(" ", 1)[1]
    client = get_auth_client()
    payload = await client.verify_token(token)

    user_id = payload.get("id")
    email = payload.get("email")
    role_values = payload.get("roles",[])

    if not user_id or not email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=GENERIC_AUTH_ERROR,
        )

    roles: list[UserRole] = []
    for value in role_values:
        try:
            roles.append(value if isinstance(value, UserRole) else UserRole(value))
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=GENERIC_AUTH_ERROR,
            ) from exc

    return AuthenticatedUser(id=str(user_id), email=str(email), roles=roles)


class RoleRequirement:
    """Dependency ensuring current user has one of the required roles."""

    def __init__(self, *allowed_roles: UserRole) -> None:
        self.allowed_roles = set(allowed_roles)

    async def __call__(self, user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        if self.allowed_roles and not any(role in self.allowed_roles for role in user.roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=GENERIC_FORBIDDEN_ERROR,
            )
        return user


def require_role(*roles: UserRole) -> RoleRequirement:
    return RoleRequirement(*roles)
