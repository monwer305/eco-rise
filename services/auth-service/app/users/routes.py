from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from eco_common.pagination import Page, PageParams

from app.auth.deps import GENERIC_AUTH_ERROR, get_current_user, require_role
from app.config_utils import Settings, get_settings
from app.db import get_db_session
from app.enums import UserRole, Visibility
from app.logging_config import get_logger
from app.models import AuditEvent, User
from app.schemas import (
    AccountDeletionRequest,
    AdminRoleUpdateRequest,
    AuditEventExport,
    MessageResponse,
    ProfileExport,
    UserOut,
    UserProfileUpdate,
)
from app.services.account_deletion import delete_account, process_deletion_now
from app.utils.rate_limiter import check_rate_limit
from app.utils.security import enforce_password_policy, hash_password, verify_password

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


@router.get("/me/export", response_model=ProfileExport)
def export_me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> ProfileExport:
    """Everything this service keeps about the caller (data export, GDPR).

    The profile plus the audit events recorded with the person's id. Never the password hash or
    refresh tokens.
    """

    events = (
        db.query(AuditEvent)
        # By id only: events recorded for the email address alone (failed logins or resets before
        # this account existed, or for an earlier account with it) are other people's IPs.
        .filter(AuditEvent.principal_id == current_user.id)
        .order_by(AuditEvent.created_at, AuditEvent.id)
        .all()
    )
    log.info("Profile exported", extra={"user_id": str(current_user.id), "audit_events": len(events)})
    return ProfileExport(
        id=current_user.id,
        email=current_user.email,
        display_name=current_user.display_name,
        visibility=Visibility(current_user.visibility),
        role=current_user.roles[0] if current_user.roles else UserRole.USER,
        email_verified=current_user.email_verified,
        created_at=current_user.created_at,
        updated_at=current_user.updated_at,
        audit_events=[AuditEventExport.model_validate(e, from_attributes=True) for e in events],
    )


@router.delete("/me", response_model=MessageResponse, status_code=status.HTTP_202_ACCEPTED)
def delete_me(
    payload: AccountDeletionRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db_session),
) -> MessageResponse:
    """Delete the caller's account (ADR 0007). Needs the password again.

    The account is gone at once (login, refresh and every token checked here stop working);
    the person's activities and leaderboard data are deleted by those services shortly after,
    through the ``account_deletions`` outbox. A wrong password is the generic 401.
    """

    ttl = check_rate_limit(
        bucket="delete_account",
        identifier=str(current_user.id),
        limit=settings.RATE_LIMIT_LOGIN_REQUESTS,
        window_seconds=settings.RATE_LIMIT_LOGIN_WINDOW_SECONDS,
    )
    if ttl is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many attempts. Please try again later.",
            headers={"Retry-After": str(ttl)},
        )
    if not verify_password(payload.password, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_ERROR)

    user_id = current_user.id
    delete_account(db, current_user)
    db.commit()
    log.info("Account deleted", extra={"user_id": str(user_id)})

    # Right after the response; the outbox worker retries until both services have done it.
    background_tasks.add_task(process_deletion_now, user_id)
    return MessageResponse(
        message="Your account has been deleted. Your activities and points will be removed within minutes."
    )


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
