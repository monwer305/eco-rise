from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from eco_common.pagination import Page, PageParams

from app.auth.deps import get_current_user, require_role
from app.db import get_db_session
from app.enums import UserRole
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

    return UserOut.model_validate(current_user, from_attributes=True)


@router.patch("/me", response_model=MessageResponse)
def update_me(
    payload: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> MessageResponse:
    """Allow users to update their own profile details.

    Args:
        payload (UserProfileUpdate): Desired profile changes.
        current_user (User): The user performing the update.

    Returns:
        MessageResponse: Confirmation that the update was applied.
    """

    user = db.query(User).filter(User.id == current_user.id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    if payload.display_name is not None:
        user.display_name = payload.display_name.strip() or None
    if payload.visibility is not None:
        user.visibility = payload.visibility.value

    if payload.password:
        try:
            enforce_password_policy(payload.password)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
            )
        user.password_hash = hash_password(payload.password)

    user.updated_by = current_user.id
    db.add(user)
    db.commit()
    db.refresh(user)

    log.info("Profile updated", extra={"user_id": str(user.id)})
    return MessageResponse(message="Profile updated")


@admin_router.get("/users", response_model=Page[UserOut])
def list_users(
    _: User = Depends(require_role(UserRole.ORG_ADMIN, UserRole.SUPER_ADMIN)),
    db: Session = Depends(get_db_session),
    page: PageParams = Depends(),
    email: str | None = Query(None),
    role: UserRole | None = Query(None),
) -> Page[UserOut]:
    """List all users (org_admin and super_admin only).

    Args:
        _ (User): Unused dependency ensuring the caller has sufficient role.

    Returns:
        Page[UserOut]: One page of users, newest first, with the total matching.
    """

    query = db.query(User)
    if email:
        query = query.filter(User.email.ilike(f"%{email.lower()}%"))
    if role:
        query = query.filter(User.role == role)

    total = query.count()
    users = query.order_by(User.created_at.desc(), User.id).offset(page.offset).limit(page.limit).all()
    log.info(
        "Admin listing users",
        extra={"count": len(users), "offset": page.offset, "limit": page.limit},
    )
    return Page.of([UserOut.model_validate(user, from_attributes=True) for user in users], total, page)


@admin_router.patch(
    "/users/{user_id}/roles",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
)
def update_user_role(
    user_id: UUID,
    payload: AdminRoleUpdateRequest,
    acting_admin: User = Depends(require_role(UserRole.SUPER_ADMIN)),
    db: Session = Depends(get_db_session),
) -> MessageResponse:
    """Elevate or reduce a user's role (super_admin only).

    Args:
        user_id (UUID): Identifier of the user whose role changes.
        payload (AdminRoleUpdateRequest): Requested role update.
        _ (User): Unused dependency that enforces the super-admin role.

    Returns:
        MessageResponse: Confirmation message for the update.
    """

    if not payload.roles:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Roles list required",
        )

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    user.roles = payload.roles
    user.updated_by = acting_admin.id
    db.add(user)
    db.commit()

    log.info(
        "User role updated",
        extra={"user_id": str(user_id), "new_roles": payload.roles},
    )
    return MessageResponse(message="Role updated")
