from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.auth.deps import get_current_user, require_role
from app.enums import UserRole
from app.config_utils import ConfigMapper
from app.db import get_db
from app.logging_config import get_logger
from app.models import User
from app.schemas import (
    AdminRoleUpdateRequest,
    MessageResponse,
    UserOut,
    UserProfileUpdate,
)
from app.utils.security import enforce_password_policy, hash_password


log = get_logger(__name__)

router = APIRouter(prefix="/users", tags=["users"])
admin_router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)) -> UserOut:
    """Return the current authenticated user.

    Args:
        current_user (User): Injected user retrieved from the access token.

    Returns:
        UserOut: Serialised representation of the active user.
    """

    return current_user


@router.patch("/me", response_model=MessageResponse)
def update_me(
    payload: UserProfileUpdate, current_user: User = Depends(get_current_user)
) -> MessageResponse:
    """Allow users to update their own profile details.

    Args:
        payload (UserProfileUpdate): Desired profile changes.
        current_user (User): The user performing the update.

    Returns:
        MessageResponse: Confirmation that the update was applied.
    """

    settings = ConfigMapper.get()
    with get_db(settings.database_uri) as db:
        user = db.query(User).filter(User.id == current_user.id).first()
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
            )

        if payload.display_name is not None:
            user.display_name = payload.display_name

        if payload.password:
            try:
                enforce_password_policy(payload.password)
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
                )
            user.password_hash = hash_password(payload.password)

        db.add(user)
        db.commit()
        db.refresh(user)

    log.info("Profile updated", extra={"user_id": str(user.id)})
    return MessageResponse(message="Profile updated")


@admin_router.get("/users", response_model=List[UserOut])
def list_users(
    _: User = Depends(require_role(UserRole.ORG_ADMIN, UserRole.SUPER_ADMIN))
) -> List[UserOut]:
    """List all users (org_admin and super_admin only).

    Args:
        _ (User): Unused dependency ensuring the caller has sufficient role.

    Returns:
        list[UserOut]: Collection of users in the system.
    """

    settings = ConfigMapper.get()
    with get_db(settings.database_uri) as db:
        users = db.query(User).all()
    log.info("Admin listing users", extra={"count": len(users)})
    return users


@admin_router.patch(
    "/users/{user_id}/role",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
)
def update_user_role(
    user_id: UUID,
    payload: AdminRoleUpdateRequest,
    _: User = Depends(require_role(UserRole.SUPER_ADMIN)),
) -> MessageResponse:
    """Elevate or reduce a user's role (super_admin only).

    Args:
        user_id (UUID): Identifier of the user whose role changes.
        payload (AdminRoleUpdateRequest): Requested role update.
        _ (User): Unused dependency that enforces the super-admin role.

    Returns:
        MessageResponse: Confirmation message for the update.
    """

    settings = ConfigMapper.get()
    with get_db(settings.database_uri) as db:
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
            )

        user.role = payload.role
        db.add(user)
        db.commit()

    log.info(
        "User role updated",
        extra={"user_id": str(user_id), "new_role": payload.role},
    )
    return MessageResponse(message="Role updated")
