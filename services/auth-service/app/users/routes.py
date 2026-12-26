from __future__ import annotations

from collections.abc import AsyncGenerator
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartParser

from eco_common.errors import api_error
from eco_common.pagination import Page, PageParams

from app.auth.deps import GENERIC_AUTH_ERROR, get_current_user, require_role
from app.config_utils import Settings, get_settings
from app.db import get_db_session
from app.enums import AuditEventType, UserRole, Visibility
from app.logging_config import get_logger
from app.models import AuditEvent, User
from app.schemas import (
    AccountDeletionRequest,
    AdminRoleUpdateRequest,
    AuditEventExport,
    MeOut,
    MessageResponse,
    ProfileExport,
    UserOut,
    UserProfileUpdate,
)
from app.services import avatar_storage, avatars
from app.services.account_deletion import delete_account, process_deletion_now
from app.services.refresh_tokens import lock_user, revoke_refresh_tokens
from app.services.super_admins import ensure_not_last_super_admin
from app.user_settings import UserSettings, UserSettingsPatch, effective_settings, merge_settings
from app.utils.audit import add_audit_event
from app.utils.rate_limiter import check_rate_limit
from app.utils.security import (
    WeakPassword,
    enforce_password_policy,
    hash_password,
    verify_password,
    weak_password_error,
)

log = get_logger(__name__)

router = APIRouter(prefix="/users", tags=["users"])
admin_router = APIRouter(prefix="/admin", tags=["admin"])


def me_out(user: User) -> MeOut:
    """The caller's own profile, with their settings (defaults filled in)."""
    profile = UserOut.model_validate(user, from_attributes=True)
    return MeOut(**profile.model_dump(), settings=effective_settings(user.settings))


@router.get("/me", response_model=MeOut)
def get_me(current_user: User = Depends(get_current_user)) -> MeOut:
    """Return the current authenticated user, with their settings and profile picture."""

    return me_out(current_user)


@router.get("/me/settings", response_model=UserSettings)
def get_my_settings(current_user: User = Depends(get_current_user)) -> UserSettings:
    """The caller's settings, defaults filled in (preferences only for now: ADR 0009)."""
    return effective_settings(current_user.settings)


@router.patch("/me/settings", response_model=UserSettings)
def update_my_settings(
    payload: UserSettingsPatch,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> UserSettings:
    """Change some settings: only the keys sent change (nested ``notifications`` too); ``null``
    puts one back to its default; unknown keys are 422. Returns the full settings."""
    current_user.settings = merge_settings(current_user.settings, payload)
    current_user.updated_by = current_user.id
    db.add(current_user)
    db.commit()
    db.refresh(current_user)
    log.info("Settings updated", extra={"user_id": str(current_user.id), "keys": sorted(payload.model_fields_set)})
    return effective_settings(current_user.settings)


# Room for the multipart boundaries and headers around the file itself.
MULTIPART_OVERHEAD_BYTES = 64 * 1024
AVATAR_UNAVAILABLE = "Profile pictures are unavailable right now. Please try again later."
AVATAR_BUSY = "Too many pictures are being processed right now. Please try again in a moment."
AVATAR_BUSY_RETRY_SECONDS = 5


def _too_large(max_bytes: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        detail=f"The picture must be at most {max_bytes // (1024 * 1024)} MB",
    )


async def _read_upload(request: Request, max_bytes: int) -> bytes:
    """The ``file`` part of a multipart body, refusing anything too large while it arrives."""
    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data"):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Send multipart/form-data with the picture in a 'file' field",
        )
    limit = max_bytes + MULTIPART_OVERHEAD_BYTES
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > limit:
        raise _too_large(max_bytes)
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > limit:
            raise _too_large(max_bytes)

    async def _body() -> AsyncGenerator[bytes, None]:
        yield bytes(body)

    try:
        form = await MultiPartParser(request.headers, _body(), max_files=1, max_fields=10).parse()
    except Exception as exc:  # pylint: disable=broad-except
        # MultiPartException, python-multipart's own parse errors, bad boundaries...: all the
        # caller's fault, never a 500.
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Malformed multipart body") from exc
    upload = form.get("file")
    if not isinstance(upload, UploadFile):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="The picture must be sent in a 'file' field"
        )
    try:
        data = await upload.read(max_bytes + 1)
    finally:
        await form.close()
    if len(data) > max_bytes:
        raise _too_large(max_bytes)
    return data


def _lock_user(db: Session, user_id: UUID) -> User:
    """The caller's row, locked until commit: uploads, removals and the account's deletion of
    one person happen one after the other. Gone (deleted meanwhile): the generic 401."""
    locked = db.query(User).filter(User.id == user_id).with_for_update().populate_existing().first()
    if locked is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_ERROR)
    return locked


def _current_key(user: User) -> str | None:
    """The storage key of the person's current picture, from its URL."""
    if not user.avatar_url:
        return None
    marker = avatar_storage.user_prefix(user.id)
    at = user.avatar_url.rfind(marker)
    return user.avatar_url[at:] if at >= 0 else None


def _store_avatar(db: Session, user: User, data: bytes) -> MeOut:
    storage = avatar_storage.get_avatar_storage()
    if storage is None:
        raise api_error(503, "avatars_unavailable", AVATAR_UNAVAILABLE)
    try:
        image = avatars.process_avatar(data)
    except avatars.UnsupportedImage as exc:
        raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=str(exc)) from exc
    except avatars.InvalidImage as exc:
        raise api_error(422, "invalid_image", str(exc)) from exc
    except avatars.AvatarsBusy as exc:
        raise api_error(503, "avatars_busy", AVATAR_BUSY, headers={"Retry-After": str(AVATAR_BUSY_RETRY_SECONDS)}) from exc

    # Decoding happened unlocked; from here on the row is locked until commit, so two uploads
    # can't delete each other's picture, and an upload can't slip in after the account's deletion
    # swept the prefix (the deletion waits for this commit, or this finds the row gone).
    user = _lock_user(db, user.id)
    previous = _current_key(user)
    key = avatars.new_key(user.id)
    try:
        storage.put(key, image, avatars.CONTENT_TYPE)
    except avatar_storage.StorageUnavailable as exc:
        db.rollback()
        raise api_error(503, "avatars_unavailable", AVATAR_UNAVAILABLE) from exc
    try:
        # Leftovers of earlier failures; the current picture stays until the new URL is committed.
        storage.delete_prefix(avatar_storage.user_prefix(user.id), keep={key} | ({previous} if previous else set()))
    except avatar_storage.StorageUnavailable:
        log.warning("Old profile pictures not deleted yet", extra={"user_id": str(user.id)})
    user.avatar_url = avatar_storage.public_url(key)
    user.updated_by = user.id
    db.add(user)
    db.commit()
    db.refresh(user)
    if previous:
        try:
            # No longer referenced by anyone: safe to delete without the lock.
            storage.delete_prefix(previous)
        except avatar_storage.StorageUnavailable:
            # Swept by the next upload, removal or the account's deletion.
            log.warning("Previous profile picture not deleted yet", extra={"user_id": str(user.id)})
    log.info("Profile picture updated", extra={"user_id": str(user.id), "bytes_in": len(data), "bytes_out": len(image)})
    return me_out(user)


@router.put(
    "/me/avatar",
    response_model=MeOut,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["file"],
                        "properties": {"file": {"type": "string", "format": "binary"}},
                    }
                }
            },
        }
    },
)
async def put_my_avatar(
    request: Request,
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db_session),
) -> MeOut:
    """Set the profile picture: multipart ``file``, JPEG/PNG/WebP (by its bytes), at most
    ``AVATAR_MAX_BYTES``. Stored re-encoded as a 256x256 WebP without metadata (ADR 0009).

    413 too large, 415 not JPEG/PNG/WebP (or not multipart), 422 undecodable, too many pixels
    or a malformed body, 429 past AVATAR_UPLOAD_RATE_LIMIT per person, 503 ``avatars_busy``
    (all processing slots taken; Retry-After) or ``avatars_unavailable`` (storage). Returns the
    profile with the new ``avatar_url``.
    """
    ttl = await run_in_threadpool(  # it may wait for Redis
        check_rate_limit,
        bucket="avatar_upload",
        identifier=str(current_user.id),
        limit=settings.AVATAR_UPLOAD_RATE_LIMIT,
        window_seconds=settings.AVATAR_UPLOAD_RATE_WINDOW_SECONDS,
    )
    if ttl is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many picture uploads. Please try again later.",
            headers={"Retry-After": str(ttl)},
        )
    data = await _read_upload(request, settings.AVATAR_MAX_BYTES)
    # Decoding and storage block: off the event loop.
    return await run_in_threadpool(_store_avatar, db, current_user, data)


@router.delete("/me/avatar", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def delete_my_avatar(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> Response:
    """Remove the profile picture (204, also when there is none). 503 if storage is down."""
    if current_user.avatar_url is not None:
        storage = avatar_storage.get_avatar_storage()
        if storage is None:
            raise api_error(503, "avatars_unavailable", AVATAR_UNAVAILABLE)
        user = _lock_user(db, current_user.id)  # one change at a time (see _store_avatar)
        try:
            storage.delete_prefix(avatar_storage.user_prefix(user.id))
        except avatar_storage.StorageUnavailable as exc:
            db.rollback()
            raise api_error(503, "avatars_unavailable", AVATAR_UNAVAILABLE) from exc
        user.avatar_url = None
        user.updated_by = user.id
        db.add(user)
        db.commit()
        log.info("Profile picture removed", extra={"user_id": str(user.id)})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _limit_password_tries(user_id: UUID, settings: Settings) -> None:
    """429 past the login limit. One count per person for every route that asks a logged-in person
    for the password again, so a stolen access token gets one set of guesses, not one per route."""
    ttl = check_rate_limit(
        bucket="confirm_password",
        identifier=str(user_id),
        limit=settings.RATE_LIMIT_LOGIN_REQUESTS,
        window_seconds=settings.RATE_LIMIT_LOGIN_WINDOW_SECONDS,
    )
    if ttl is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many attempts. Please try again later.",
            headers={"Retry-After": str(ttl)},
        )


def _check_current_password(user_id: UUID, checked_hash: str, payload: UserProfileUpdate, settings: Settings) -> bool:
    """Whether ``current_password`` is right (slow: before the row lock); raises for anything that
    can be refused without trying it. The new password's rules come first: they are public, say
    nothing about the current one, and breaking them doesn't use up a try."""
    if payload.current_password is None:
        raise api_error(400, "current_password_required", "Enter your current password to change it")
    try:
        enforce_password_policy(payload.password)
    except WeakPassword as exc:
        raise weak_password_error(exc) from None
    _limit_password_tries(user_id, settings)
    return verify_password(payload.current_password, checked_hash)


@router.patch("/me", response_model=MessageResponse)
def update_me(
    payload: UserProfileUpdate,
    request: Request,
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db_session),
) -> MessageResponse:
    """Allow users to update their own profile details.

    A new ``password`` needs ``current_password``, so a stolen access token can't take the account
    over. When it's refused, nothing else in the request is applied. A wrong one is 403, not
    401: the apps answer a 401 by refreshing the session.

    Args:
        payload (UserProfileUpdate): Desired profile changes.
        current_user (User): The user performing the update.

    Returns:
        MessageResponse: Confirmation that the update was applied.
    """

    password_hash = checked_hash = None
    if payload.password is not None:  # "" is refused by the policy, not ignored
        checked_hash = current_user.password_hash
        if _check_current_password(current_user.id, checked_hash, payload, settings):
            password_hash = hash_password(payload.password)  # slow: before taking the lock
        # The same row lock as /auth/reset-password, login and refresh: none can interleave.
        user = lock_user(db, current_user.id)
    else:
        user = db.query(User).filter(User.id == current_user.id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )

    if payload.password is not None:
        # Refused too if the password changed since it was checked (a reset, another change).
        problem = None
        if password_hash is None:
            problem = "wrong_current_password"
        elif user.password_hash != checked_hash:
            problem = "password_changed_meanwhile"
        add_audit_event(
            db,
            AuditEventType.AUTH_PASSWORD_CHANGE_FAILURE if problem else AuditEventType.AUTH_PASSWORD_CHANGE_SUCCESS,
            principal_id=user.id,
            principal_email=user.email,
            ip_address=request.client.host if request.client else "unknown",
            user_agent=request.headers.get("user-agent"),
            success=problem is None,
            details={"reason": problem} if problem else None,
        )
        if problem:
            db.commit()
            log.warning("Password change refused", extra={"user_id": str(user.id)})
            raise api_error(403, "current_password_wrong", "That isn't your current password")

    if payload.display_name is not None:
        user.display_name = payload.display_name or None
    if payload.visibility is not None:
        user.visibility = payload.visibility.value

    if password_hash is not None:
        user.password_hash = password_hash
        # Every session ends, this one's refresh token too (known issue #25); same transaction.
        revoke_refresh_tokens(db, user.id)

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
        avatar_url=current_user.avatar_url,
        settings=effective_settings(current_user.settings),
        created_at=current_user.created_at,
        updated_at=current_user.updated_at,
        audit_events=[AuditEventExport.model_validate(e, from_attributes=True) for e in events],
    )


@router.delete("/me", response_model=MessageResponse, status_code=status.HTTP_202_ACCEPTED)
def delete_me(
    payload: AccountDeletionRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db_session),
) -> MessageResponse:
    """Delete the caller's account (ADR 0007). Needs the password again.

    The account is gone at once (login, refresh and every token checked here stop working);
    the person's activities and leaderboard data are deleted by those services shortly after,
    through the ``account_deletions`` outbox. A wrong password is the generic 401; the only
    active super admin gets 409 ``last_super_admin``.
    """

    _limit_password_tries(current_user.id, settings)
    if not verify_password(payload.password, current_user.password_hash):
        user = _lock_user(db, current_user.id)  # gone meanwhile: the same 401, nothing recorded
        add_audit_event(
            db,
            AuditEventType.AUTH_ACCOUNT_DELETION_FAILURE,
            principal_id=user.id,
            principal_email=user.email,
            ip_address=request.client.host if request.client else "unknown",
            user_agent=request.headers.get("user-agent"),
            success=False,
            details={"reason": "wrong_password"},
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_ERROR)

    user_id = current_user.id
    # 409 last_super_admin; locks the super admins' rows until the commit (known issue #10).
    ensure_not_last_super_admin(db, user_id)
    # After the super admins' locks (same order as every caller: no deadlock). Identical
    # requests at once wait here; the first deletes, the others find the account gone (401).
    delete_account(db, _lock_user(db, user_id))
    db.commit()
    log.info("Account deleted", extra={"user_id": str(user_id)})

    # Right after the response; the outbox worker retries until both services have done it.
    background_tasks.add_task(process_deletion_now, user_id)
    return MessageResponse(
        message="Your account has been deleted. Your activities and points will be removed within minutes."
    )


@admin_router.get("/users", response_model=Page[UserOut])
def list_users(
    _: User = Depends(require_role(UserRole.SUPER_ADMIN)),
    db: Session = Depends(get_db_session),
    page: PageParams = Depends(),
    email: str | None = Query(None),
    role: UserRole | None = Query(None),
) -> Page[UserOut]:
    """List all users (super_admin only).

    It shows everyone's email, anonymous people included, so org_admin is refused until
    organisations exist and it can be limited to their own (Phase 5).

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

    Taking the role away from the only active super admin (themselves included) is 409
    ``last_super_admin``.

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

    if payload.roles[0] != UserRole.SUPER_ADMIN:
        # 409 last_super_admin; locks the super admins' rows until the commit (known issue #10).
        ensure_not_last_super_admin(db, user_id)

    user = db.query(User).filter(User.id == user_id).populate_existing().first()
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
