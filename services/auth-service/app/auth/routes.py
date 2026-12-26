import datetime
from typing import Tuple
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from eco_common.errors import api_error

from app.auth.deps import get_current_user
from app.config_utils import Settings, get_settings
from app.db import get_db_session
from app.enums import AuditEventType, UserRole
from app.logging_config import get_logger
from app.models import RefreshToken, User, utcnow
from app.schemas import (
    AuthLoginRequest,
    AuthRegisterRequest,
    ForgotPasswordRequest,
    LogoutRequest,
    MessageResponse,
    PasswordPolicy,
    RefreshRequest,
    ResetPasswordRequest,
    ResendVerificationRequest,
    TokenResponse,
    UserOut,
    VerifyEmailRequest,
)
from app.services.refresh_tokens import (
    find_refresh_token,
    is_reuse,
    lock_user,
    revoke_family,
    revoke_refresh_tokens,
)
from app.utils.audit import add_audit_event, record_audit_event
from app.utils.jwt import (
    create_access_token,
    create_email_verification_token,
    create_refresh_token,
    create_reset_token,
    decode_token,
)
from app.utils.notify import send_email
from app.utils.rate_limiter import check_rate_limit
from app.utils.security import (
    enforce_password_policy,
    hash_password,
    hash_token,
    PASSWORD_MAX_BYTES,
    WeakPassword,
    email_log_ref,
    password_fingerprint_matches,
    required_password_rules,
    verify_password,
    weak_password_error,
)

router = APIRouter(prefix="/auth", tags=["auth"])
log = get_logger(__name__)

GENERIC_AUTH_ERROR = "Authentication failed"
GENERIC_REQUEST_ERROR = "Unable to process request"

def _store_refresh_token(
    db: Session, token_str: str, user_id: UUID, jti: str, expires_at
) -> RefreshToken:
    """Persist a hashed refresh token for rotation and revocation.

    Args:
        db (Session): Active database session.
        token_str (str): Newly issued refresh token in plaintext.
        user_id (UUID): Identifier of the owning user.
        jti (str): Unique token identifier (JWT ID).
        expires_at: Expiration timestamp for the refresh token.

    Returns:
        RefreshToken: The ORM instance representing the stored token.
    """

    rt = RefreshToken(
        jti=jti,
        token_hash=hash_token(token_str),
        user_id=user_id,
        expires_at=expires_at,
    )
    db.add(rt)
    db.commit()
    db.refresh(rt)
    log.debug(
        "Refresh token stored",
        extra={"user_id": str(user_id), "jti": jti},
    )
    return rt


def _rotate_refresh_token(
    db: Session,
    old_rt: RefreshToken,
    user_id: UUID,
    email: str,
    roles: list[UserRole],
) -> Tuple[str, str]:
    """Revoke an existing refresh token and issue replacements.

    Args:
        db (Session): Active database session.
        old_rt (RefreshToken): Token record being rotated out.
        user_id (UUID): Identifier of the owning user.
        email (str): User email embedded in the new tokens.
        roles (list[UserRole]): Role claims to embed within the new tokens.

    Returns:
        Tuple[str, str]: Pair of ``(access_token, refresh_token)`` strings.
    """

    old_rt.revoked = True
    old_rt.rotated_at = utcnow()

    refresh_info = create_refresh_token(
        subject=str(user_id), email=email, roles=roles
    )
    new_token = refresh_info["token"]

    new_rt = RefreshToken(
        jti=refresh_info["jti"],
        token_hash=hash_token(new_token),
        user_id=user_id,
        family_id=old_rt.family_id,
        expires_at=refresh_info["expires_at"],
    )
    db.add(new_rt)
    db.commit()

    access_token = create_access_token(
        subject=str(user_id), email=email, roles=roles
    )
    log.info(
        "Refresh token rotated",
        extra={"user_id": str(user_id), "jti": refresh_info["jti"]},
    )
    return access_token, new_token


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(
    payload: AuthRegisterRequest,
    background_tasks: BackgroundTasks,
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db_session),
) -> UserOut:
    """Register a new end user with the default ``user`` role.

    Args:
        payload (AuthRegisterRequest): Incoming registration data.

    Returns:
        UserOut: Newly created user serialised for the API response.
    """

    canonical_email = payload.email.strip().lower()

    try:
        enforce_password_policy(payload.password)
    except WeakPassword as exc:
        log.debug("Password policy violation", extra={"unmet": exc.unmet})
        raise weak_password_error(exc) from None
    existing = db.query(User).filter(User.email == canonical_email).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=GENERIC_REQUEST_ERROR,
        )

    allowed_domains = {domain.lower() for domain in settings.ALLOWED_EMAIL_DOMAINS}
    if allowed_domains:
        domain = payload.email.split("@")[-1].lower()
        if domain not in allowed_domains:
            log.debug(
                "Registration blocked for disallowed domain",
                extra={"domain": domain},
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=GENERIC_REQUEST_ERROR,
            )

    user = User(
        email=canonical_email,
        password_hash=hash_password(payload.password),
        display_name=payload.display_name or None,
        role=UserRole.USER,
    )
    db.add(user)
    db.flush()  # ensure primary key assigned
    user.created_by = user.id
    user.updated_by = user.id
    db.commit()
    db.refresh(user)
    log.info("User registered", extra={"user_id": str(user.id)})
    background_tasks.add_task(send_verification_email, str(user.id), user.email, settings)
    return UserOut.model_validate(user, from_attributes=True)


def send_verification_email(user_id: str, email: str, settings: Settings) -> None:
    """Email the link that confirms the address (after the response, never failing the request)."""
    hours = settings.EMAIL_VERIFICATION_EXPIRES_HOURS
    token = create_email_verification_token(user_id, email, hours)
    link = f"{settings.APP_URL.rstrip('/')}/verify-email?token={token}"
    body = (
        "<p>Welcome to EcoRise!</p>"
        "<p>Please confirm your email address, so you can always get back into your account:</p>"
        f"<p><a href=\"{link}\">Confirm my email</a></p>"
        f"<p>This link works for {hours} hours. If you didn't sign up, you can ignore this email.</p>"
    )
    send_email(email, "Confirm your email for EcoRise", body)


@router.post("/verify-email", response_model=UserOut)
def verify_email(payload: VerifyEmailRequest, db: Session = Depends(get_db_session)) -> UserOut:
    """Confirm an email address with the token from the link. Again with a valid token: no-op."""
    invalid = api_error(400, "invalid_verification_token", "This link is invalid or has expired")
    try:
        claims = decode_token(payload.token)
        user_id = UUID(str(claims.get("sub")))
    except Exception as exc:  # pylint: disable=broad-except  # any bad token is the same answer
        raise invalid from exc
    if claims.get("type") != "verify_email":
        raise invalid
    user = db.query(User).filter(User.id == user_id).first()
    # The token proves ownership of the address it names; useless once the account's email changed.
    if user is None or user.email != claims.get("email"):
        raise invalid
    if user.email_verified_at is None:
        user.email_verified_at = datetime.datetime.now(datetime.timezone.utc)
        db.commit()
        db.refresh(user)
        log.info("Email verified", extra={"user_id": str(user.id)})
    return UserOut.model_validate(user, from_attributes=True)


@router.post("/verify-email/resend", response_model=MessageResponse)
def resend_verification_email(
    payload: ResendVerificationRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db_session),
) -> MessageResponse:
    """Send the confirmation link again. Needs no login (someone may be unable to log in without
    it), and answers the same whether or not the account exists or is already verified."""
    client_host = request.client.host if request.client else "unknown"
    canonical_email = payload.email.strip().lower()
    window = settings.RATE_LIMIT_VERIFICATION_EMAIL_WINDOW_SECONDS
    ttl = check_rate_limit(
        bucket="verify-email",
        identifier=f"{client_host}:{canonical_email}",
        limit=settings.RATE_LIMIT_VERIFICATION_EMAIL_REQUESTS,
        window_seconds=window,
    ) or check_rate_limit(
        bucket="verify-email-address",
        identifier=canonical_email,
        limit=settings.RATE_LIMIT_VERIFICATION_EMAIL_PER_ADDRESS,
        window_seconds=window,
    )
    if ttl is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many verification emails. Please try again later.",
            headers={"Retry-After": str(ttl)},
        )
    user = db.query(User).filter(User.email == canonical_email).first()
    if user is not None and user.email_verified_at is None and user.is_active and not user.disabled:
        background_tasks.add_task(send_verification_email, str(user.id), user.email, settings)
    return MessageResponse(message="If that account needs confirming, we've sent the link")


@router.post("/login", response_model=TokenResponse)
def login(
    payload: AuthLoginRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db_session),
) -> TokenResponse:
    """Authenticate a user via email/password and issue tokens.

    Args:
        payload (AuthLoginRequest): Login credentials supplied by the client.

    Returns:
        TokenResponse: Access and refresh tokens for the authenticated user.
    """

    client_host = request.client.host if request.client else "unknown"
    identifier = f"{client_host}:{payload.email.lower()}"
    ttl = check_rate_limit(
        bucket="login",
        identifier=identifier,
        limit=settings.RATE_LIMIT_LOGIN_REQUESTS,
        window_seconds=settings.RATE_LIMIT_LOGIN_WINDOW_SECONDS,
    )
    if ttl is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Please try again later.",
            headers={"Retry-After": str(ttl)},
        )
    user_agent = request.headers.get("user-agent")
    canonical_email = payload.email.strip().lower()

    user = db.query(User).filter(User.email == canonical_email).first()
    # Always, also for an unknown email: the answer must not come faster when there's no account.
    password_ok = verify_password(payload.password, user.password_hash if user else None)
    if not user or not password_ok:
        log.warning(
            "Login failed",
            # Never the address (#14): the id when the account exists, else a keyed hash.
            extra={
                "user_id": str(user.id) if user else None,
                "email_ref": None if user else email_log_ref(canonical_email),
                "reason": "invalid_credentials",
            },
        )
        record_audit_event(
            AuditEventType.AUTH_LOGIN_FAILURE,
            principal_id=user.id if user else None,
            principal_email=canonical_email,
            ip_address=client_host,
            user_agent=user_agent,
            success=False,
            details={"reason": "invalid_credentials"},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=GENERIC_AUTH_ERROR,
        )
    if user.disabled or not user.is_active:
        log.warning(
            "Login blocked for inactive account",
            extra={"user_id": str(user.id)},
        )
        record_audit_event(
            AuditEventType.AUTH_LOGIN_FAILURE,
            principal_id=user.id,
            principal_email=canonical_email,
            ip_address=client_host,
            user_agent=user_agent,
            success=False,
            details={"reason": "account_disabled"},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=GENERIC_AUTH_ERROR,
        )

    if settings.REQUIRE_VERIFIED_EMAIL and user.email_verified_at is None:
        # Only after the password matched, so it reveals nothing about other accounts.
        record_audit_event(
            AuditEventType.AUTH_LOGIN_FAILURE,
            principal_id=user.id,
            principal_email=canonical_email,
            ip_address=client_host,
            user_agent=user_agent,
            success=False,
            details={"reason": "email_not_verified"},
        )
        raise api_error(
            403, "email_not_verified", "Please confirm your email address first; we can send the link again"
        )

    # The password was checked without a lock (bcrypt is slow): if it changed since, or the account
    # was disabled or deleted, this login must not start a session (known issue #16).
    user_id, checked_hash = user.id, user.password_hash
    user = lock_user(db, user_id)
    if user is None or user.password_hash != checked_hash or user.disabled or not user.is_active:
        log.warning("Login refused: the account changed meanwhile", extra={"user_id": str(user_id)})
        # Nothing about a person whose account is gone: its deletion already cleared their events.
        person = {} if user is None else {
            "principal_id": user_id,
            "principal_email": canonical_email,
            "ip_address": client_host,
            "user_agent": user_agent,
        }
        add_audit_event(
            db, AuditEventType.AUTH_LOGIN_FAILURE, success=False, details={"reason": "account_changed"}, **person
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=GENERIC_AUTH_ERROR,
        )

    access_token = create_access_token(
        subject=str(user.id), email=user.email, roles=user.roles
    )
    refresh_info = create_refresh_token(
        subject=str(user.id), email=user.email, roles=user.roles
    )
    _store_refresh_token(
        db,
        refresh_info["token"],
        user.id,
        refresh_info["jti"],
        refresh_info["expires_at"],
    )

    log.info("User login successful", extra={"user_id": str(user.id)})
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_info["token"],
    )


@router.get("/verify", response_model=UserOut)
def verify(current_user: User = Depends(get_current_user)) -> UserOut:
    """Validate the bearer token and return the associated user."""

    return UserOut.model_validate(current_user, from_attributes=True)


def _end_reused_session(db: Session, user: User, token: RefreshToken, request: Request) -> None:
    """Revoke the session a reused token came from. Audited only when that ended something, so
    replaying one old token can't fill the audit log; in the same transaction, under the
    person's lock, so an account deletion waiting for it clears that event too."""
    if not revoke_family(db, token):
        return
    add_audit_event(
        db,
        AuditEventType.AUTH_REFRESH_REUSE,
        principal_id=user.id,
        principal_email=user.email,
        ip_address=request.client.host if request.client else "unknown",
        user_agent=request.headers.get("user-agent"),
        success=False,
        details={"reason": "rotated_token_reused"},
    )
    db.commit()
    log.warning("Refresh token reused; its session was ended", extra={"user_id": str(user.id), "jti": token.jti})


@router.post("/refresh", response_model=TokenResponse)
def refresh(
    payload: RefreshRequest,
    request: Request,
    db: Session = Depends(get_db_session),
) -> TokenResponse:
    """Rotate refresh tokens and issue a new access token.

    One token works once, also for simultaneous requests. Presenting it again after the grace
    period means that someone kept a copy, so the whole session ends (ADR 0008). Every refusal is
    the same 401.

    Args:
        payload (RefreshRequest): Request containing the current refresh token.

    Returns:
        TokenResponse: Newly minted access token and rotated refresh token.
    """

    try:
        token_payload = decode_token(payload.refresh_token)
    except Exception as exc:
        log.debug("Refresh token decode failed", extra={"reason": str(exc)})
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=GENERIC_AUTH_ERROR,
        )

    if token_payload.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=GENERIC_AUTH_ERROR,
        )

    try:
        user_id = UUID(token_payload.get("sub"))
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=GENERIC_AUTH_ERROR,
        )

    jti = token_payload.get("jti")
    email = token_payload.get("email")

    # Held until the commit: another refresh, a logout or a password change waits for this one.
    user = lock_user(db, user_id)
    old_rt = find_refresh_token(db, user_id, jti, hash_token(payload.refresh_token))
    if user is not None and old_rt is not None and old_rt.revoked and is_reuse(old_rt):
        _end_reused_session(db, user, old_rt, request)
    if user is None or not user.is_active or user.disabled or old_rt is None or old_rt.revoked:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=GENERIC_AUTH_ERROR,
        )

    access_token, new_refresh = _rotate_refresh_token(
        db, old_rt, user_id, email, user.roles
    )

    log.info(
        "Refresh token exchanged",
        extra={"user_id": str(user_id), "old_jti": jti},
    )
    return TokenResponse(access_token=access_token, refresh_token=new_refresh)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(payload: LogoutRequest, db: Session = Depends(get_db_session)) -> Response:
    """End this device's session: revoke every token of the login this one came from, also when
    it was just exchanged by a refresh racing this call.

    Always 204: an unknown, invalid, expired or already revoked token gets the same answer, so
    the endpoint reveals nothing about tokens. The access token stays valid until it expires.
    """

    try:
        token_payload = decode_token(payload.refresh_token)
        user_id = UUID(str(token_payload.get("sub")))
    except Exception:  # pylint: disable=broad-except  # any bad token is the same answer
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    if token_payload.get("type") != "refresh":
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    lock_user(db, user_id)
    rt = find_refresh_token(db, user_id, token_payload.get("jti"), hash_token(payload.refresh_token))
    if rt is not None and revoke_family(db, rt):
        log.info("Session ended (logout)", extra={"user_id": str(user_id), "jti": rt.jti})
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
def logout_all(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db_session),
) -> Response:
    """Revoke every refresh token of the caller (log out on all devices). Needs an access token;
    access tokens already issued stay valid until they expire."""

    lock_user(db, current_user.id)  # a refresh in flight finishes first, then loses its token too
    revoked = revoke_refresh_tokens(db, current_user.id)
    db.commit()
    log.info("All refresh tokens revoked", extra={"user_id": str(current_user.id), "revoked": revoked})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/password-policy", response_model=PasswordPolicy)
def password_policy(settings: Settings = Depends(get_settings)) -> PasswordPolicy:
    """What a new password must have: exactly what register, reset and PATCH /users/me check.

    Public, so an app can show the rules before sending, from this server's settings rather
    than a copy. ``requires`` lists ``upper``, ``lower``, ``digit``, ``symbol`` (those switched on).
    """
    return PasswordPolicy(
        min_length=settings.PASSWORD_MIN_LENGTH, max_bytes=PASSWORD_MAX_BYTES, requires=required_password_rules()
    )


@router.post("/forgot-password", response_model=MessageResponse)
def forgot_password(
    payload: ForgotPasswordRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db_session),
) -> MessageResponse:
    """Initiate a password reset email without revealing account existence.

    Args:
        payload (ForgotPasswordRequest): Payload containing the target email.

    Returns:
        MessageResponse: Confirmation that the reset flow was triggered.
    """

    client_host = request.client.host if request.client else "unknown"
    identifier = f"{client_host}:{payload.email.lower()}"
    ttl = check_rate_limit(
        bucket="forgot-password",
        identifier=identifier,
        limit=settings.RATE_LIMIT_FORGOT_PASSWORD_REQUESTS,
        window_seconds=settings.RATE_LIMIT_FORGOT_PASSWORD_WINDOW_SECONDS,
    )
    if ttl is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many password reset requests. Please try again later.",
            headers={"Retry-After": str(ttl)},
        )
    user_agent = request.headers.get("user-agent")
    canonical_email = payload.email.lower()

    user = db.query(User).filter(User.email == canonical_email).first()
    # The same work on both paths (known issue #28): one audit write, one queued task, and the
    # token and SMTP only after the response, so its timing doesn't tell whether the account exists.
    record_audit_event(
        AuditEventType.AUTH_PASSWORD_RESET_REQUEST,
        principal_id=user.id if user else None,
        principal_email=canonical_email,
        ip_address=client_host,
        user_agent=user_agent,
        success=user is not None,
        details={"user_exists": user is not None},
    )
    background_tasks.add_task(
        _send_password_reset_email,
        str(user.id) if user else None,
        user.email if user else None,
        user.password_hash if user else None,
        settings,
    )
    return MessageResponse(message="Reset link sent if email exists")


def _send_password_reset_email(
    user_id: str | None, email: str | None, password_hash: str | None, settings: Settings
) -> None:
    """Email the reset link (after the response); a no-op for an unknown account."""
    if user_id is None or email is None:
        return
    token = create_reset_token(subject=user_id, email=email, password_hash=password_hash)
    reset_link = f"{settings.APP_URL.rstrip('/')}/reset-password?token={token}"
    body = (
        f"<p>Hello {email},</p>"
        "<p>You requested a password reset. Click the link below to set a new password:</p>"
        f"<p><a href=\"{reset_link}\">Reset Password</a></p>"
        "<p>This link will expire in 30 minutes.</p>"
    )
    send_email(email, "Password Reset Request", body)
    log.info("Password reset email sent", extra={"user_id": user_id})


@router.post("/reset-password", response_model=MessageResponse)
def reset_password(
    payload: ResetPasswordRequest,
    request: Request,
    db: Session = Depends(get_db_session),
) -> MessageResponse:
    """Reset password using a previously issued reset token.

    Args:
        payload (ResetPasswordRequest): Token and new password details.

    Returns:
        MessageResponse: Success message once the password is updated.
    """

    try:
        enforce_password_policy(payload.new_password)
    except WeakPassword as exc:
        log.debug("Password reset policy violation", extra={"unmet": exc.unmet})
        raise weak_password_error(exc) from None
    client_host = request.client.host if request.client else "unknown"
    user_agent = request.headers.get("user-agent")

    reset_principal_email = None

    try:
        token_payload = decode_token(payload.token)
    except Exception:
        record_audit_event(
            AuditEventType.AUTH_PASSWORD_RESET_FAILURE,
            principal_email="unknown",
            ip_address=client_host,
            user_agent=user_agent,
            success=False,
            details={"reason": "invalid_or_expired_token"},
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=GENERIC_AUTH_ERROR,
        )

    if token_payload.get("type") != "reset":
        record_audit_event(
            AuditEventType.AUTH_PASSWORD_RESET_FAILURE,
            principal_email=token_payload.get("email", "unknown"),
            ip_address=client_host,
            user_agent=user_agent,
            success=False,
            details={"reason": "invalid_token_type"},
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=GENERIC_AUTH_ERROR,
        )

    try:
        user_id = UUID(token_payload.get("sub"))
    except (TypeError, ValueError):
        record_audit_event(
            AuditEventType.AUTH_PASSWORD_RESET_FAILURE,
            principal_email=token_payload.get("email", "unknown"),
            ip_address=client_host,
            user_agent=user_agent,
            success=False,
            details={"reason": "invalid_token_subject"},
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=GENERIC_AUTH_ERROR,
        )

    token_email = token_payload.get("email")

    password_hash = hash_password(payload.new_password)  # slow: before taking the lock
    # Locked until the commit: two requests with the same link can't both see the old password,
    # and a refresh or login in flight can't add a token after the revocation below.
    user = lock_user(db, user_id)
    if not user:
        record_audit_event(
            AuditEventType.AUTH_PASSWORD_RESET_FAILURE,
            principal_email=token_email or "unknown",
            ip_address=client_host,
            user_agent=user_agent,
            success=False,
            details={"reason": "user_not_found"},
        )
        # The same answer as every other bad token: nothing tells a deleted account apart.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=GENERIC_AUTH_ERROR,
        )

    # One use (known issue #9): the token carries a fingerprint of the password hash it was
    # issued for, so it stops matching once the password has changed (by this link, a newer one,
    # or PATCH /users/me). Tokens without one (issued before this check) never match. Same
    # answer as an invalid token.
    if not password_fingerprint_matches(token_payload.get("pwv"), user.password_hash):
        db.rollback()
        record_audit_event(
            AuditEventType.AUTH_PASSWORD_RESET_FAILURE,
            principal_id=user.id,
            principal_email=token_email or "unknown",
            ip_address=client_host,
            user_agent=user_agent,
            success=False,
            details={"reason": "token_used_or_superseded"},
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=GENERIC_AUTH_ERROR,
        )

    # Bound to the address it was sent to (known issue #29): once the account's email changed, a
    # link mailed to the old address stops working. Inside the locked section that the
    # concurrent-reset tests cover.
    if not isinstance(token_email, str) or token_email != user.email:
        db.rollback()
        record_audit_event(
            AuditEventType.AUTH_PASSWORD_RESET_FAILURE,
            principal_id=user.id,
            principal_email=token_email if isinstance(token_email, str) else "unknown",
            ip_address=client_host,
            user_agent=user_agent,
            success=False,
            details={"reason": "email_changed"},
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=GENERIC_AUTH_ERROR,
        )

    user.password_hash = password_hash
    user.updated_by = user.id
    db.add(user)
    # Whoever had a session (often the reason for the reset) loses it; same transaction.
    revoked = revoke_refresh_tokens(db, user.id)
    db.commit()

    reset_principal_email = user.email

    record_audit_event(
        AuditEventType.AUTH_PASSWORD_RESET_SUCCESS,
        principal_id=user_id,
        principal_email=reset_principal_email,
        ip_address=client_host,
        user_agent=user_agent,
        success=True,
        details=None,
    )
    log.info("Password reset completed", extra={"user_id": str(user_id), "refresh_tokens_revoked": revoked})
    return MessageResponse(message="Password updated")
