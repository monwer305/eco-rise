import logging
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config_utils import ConfigMapper
from app.db import get_db
from app.enums import UserRole
from app.logging_config import get_logger
from app.models import User
from app.utils.jwt import decode_token

log = get_logger(__name__)
bearer_scheme = HTTPBearer()


def require_role(*roles: UserRole):
    """Ensure the caller has one of the permitted roles.

    Args:
        *roles (str): Allowed role names. When omitted, any authenticated
            user passes.

    Returns:
        Callable: FastAPI dependency that validates the caller's role.
    """

    role_values = {role for role in roles}

    def wrapper(user: User = Depends(get_current_user)):
        if role_values and user.role not in role_values:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return user

    return wrapper


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
):
    """Resolve the currently authenticated user from a bearer token.

    Args:
        credentials (HTTPAuthorizationCredentials): Injected bearer token
            credentials.

    Returns:
        User: The active user associated with the supplied access token.

    Raises:
        HTTPException: If the token is invalid, expired, mismatched, or the
            user cannot be found.
    """
    settings = ConfigMapper.get()
    token = credentials.credentials
    try:
        payload = decode_token(token)
    except Exception as exc:
        log.debug("Token decode failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token"
        )

    if payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect token type"
        )

    try:
        user_id = UUID(str(payload.get("sub")))
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token subject"
        )

    with get_db(settings.database_uri) as db:
        user = (
            db.query(User)
            .filter(User.id == user_id, User.is_active == True, User.disabled == False)
            .first()
        )
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
            )

    token_role = payload.get("role")
    if token_role and token_role != user.role:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Role mismatch. Please re-authenticate",
        )

    return user
