from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from sqlalchemy.orm import Session

from app.config_utils import Settings, get_settings
from app.db import get_db_session
from app.enums import UserRole
from app.logging_config import get_logger
from app.models import User
from app.utils.jwt import decode_token

log = get_logger(__name__)
bearer_scheme = HTTPBearer()

GENERIC_AUTH_ERROR = "Authentication failed"
GENERIC_FORBIDDEN_ERROR = "Access denied"


def _user_role_set(user: User) -> set[UserRole]:
    """Normalise roles stored on the user into a comparable set."""

    roles: set[UserRole] = set()
    for role in getattr(user, "roles", []) or []:
        if role is None:
            continue
        if isinstance(role, UserRole):
            roles.add(role)
        else:
            try:
                roles.add(UserRole(role))
            except ValueError:
                log.warning(
                    "Unknown role on user",
                    extra={"role": role, "user_id": str(getattr(user, "id", "unknown"))},
                )
    if not roles:
        base_role = getattr(user, "role", None)
        if base_role is None:
            return roles
        if isinstance(base_role, UserRole):
            roles.add(base_role)
        else:
            try:
                roles.add(UserRole(base_role))
            except ValueError:
                log.warning(
                    "Unknown primary role on user",
                    extra={
                        "role": base_role,
                        "user_id": str(getattr(user, "id", "unknown")),
                    },
                )
    return roles


def require_role(*roles: UserRole):
    """Ensure the caller has one of the permitted roles.

    Args:
        *roles (str): Allowed role names. When omitted, any authenticated
            user passes.

    Returns:
        Callable: FastAPI dependency that validates the caller's role.
    """

    allowed_roles = set(roles)

    def wrapper(user: User = Depends(get_current_user)):
        if allowed_roles and _user_role_set(user).isdisjoint(allowed_roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=GENERIC_FORBIDDEN_ERROR,
            )
        return user

    return wrapper


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    _settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db_session),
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
    token = credentials.credentials
    try:
        payload = decode_token(token)
    except Exception as exc:
        log.debug("Token decode failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=GENERIC_AUTH_ERROR,
        ) from exc

    if payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=GENERIC_AUTH_ERROR,
        )

    try:
        user_id = UUID(str(payload.get("sub")))
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=GENERIC_AUTH_ERROR,
        ) from exc

    user = (
        db.query(User)
        .filter(
            User.id == user_id,
            User.is_active.is_(True),
            User.disabled.is_(False),
        )
        .first()
    )
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=GENERIC_AUTH_ERROR,
        )

    token_roles = payload.get("roles") or []

    if token_roles:
        user_role_values = {role.value for role in _user_role_set(user)}
        if not user_role_values.intersection(token_roles):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=GENERIC_AUTH_ERROR,
            )

    return user
