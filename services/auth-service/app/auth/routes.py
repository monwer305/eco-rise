from typing import Tuple
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config_utils import ConfigMapper
from app.db import get_db
from app.logging_config import get_logger
from app.enums import AuditEventType, UserRole
from app.models import RefreshToken, User
from app.schemas import (
    AuthLoginRequest,
    AuthRegisterRequest,
    ForgotPasswordRequest,
    MessageResponse,
    RefreshRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserOut,
)
from app.utils.jwt import (
    create_access_token,
    create_refresh_token,
    create_reset_token,
    decode_token,
)
from app.utils.notify import send_email
from app.utils.audit import record_audit_event
from app.utils.rate_limiter import check_rate_limit
from app.utils.security import (
    enforce_password_policy,
    hash_password,
    hash_token,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])
log = get_logger(__name__)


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
    db: Session, old_rt: RefreshToken, user_id: UUID, email: str, role: UserRole
) -> Tuple[str, str]:
    """Revoke an existing refresh token and issue replacements.

    Args:
        db (Session): Active database session.
        old_rt (RefreshToken): Token record being rotated out.
        user_id (UUID): Identifier of the owning user.
        email (str): User email embedded in the new tokens.
        role (str): Role claim to embed within the new tokens.

    Returns:
        Tuple[str, str]: Pair of ``(access_token, refresh_token)`` strings.
    """

    old_rt.revoked = True
    db.add(old_rt)

    refresh_info = create_refresh_token(
        subject=str(user_id), email=email, role=role.value
    )
    new_token = refresh_info["token"]

    new_rt = RefreshToken(
        jti=refresh_info["jti"],
        token_hash=hash_token(new_token),
        user_id=user_id,
        expires_at=refresh_info["expires_at"],
    )
    db.add(new_rt)
    db.commit()

    access_token = create_access_token(
        subject=str(user_id), email=email, role=role.value
    )
    log.info(
        "Refresh token rotated",
        extra={"user_id": str(user_id), "jti": refresh_info["jti"]},
    )
    return access_token, new_token


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(payload: AuthRegisterRequest) -> UserOut:
    """Register a new end user with the default ``user`` role.

    Args:
        payload (AuthRegisterRequest): Incoming registration data.

    Returns:
        UserOut: Newly created user serialised for the API response.
    """

    try:
        enforce_password_policy(payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    settings = ConfigMapper.get()

    with get_db(settings.database_uri) as db:
        existing = db.query(User).filter(User.email == payload.email).first()
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="User already exists"
            )

        allowed_domains = {domain.lower() for domain in settings.ALLOWED_EMAIL_DOMAINS}
        if allowed_domains:
            domain = payload.email.split("@")[-1].lower()
            if domain not in allowed_domains:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Email domain is not permitted",
                )

        user = User(
            email=payload.email,
            password_hash=hash_password(payload.password),
            display_name=payload.display_name,
            role=UserRole.USER,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        log.info("User registered", extra={"user_id": str(user.id), "email": user.email})
        return user


@router.post("/login", response_model=TokenResponse)
def login(payload: AuthLoginRequest, request: Request) -> TokenResponse:
    """Authenticate a user via email/password and issue tokens.

    Args:
        payload (AuthLoginRequest): Login credentials supplied by the client.

    Returns:
        TokenResponse: Access and refresh tokens for the authenticated user.
    """

    settings = ConfigMapper.get()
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
    canonical_email = payload.email.lower()

    with get_db(settings.database_uri) as db:
        user = db.query(User).filter(User.email == canonical_email).first()
        if not user or not verify_password(payload.password, user.password_hash):
            log.warning(
                "Login failed",
                extra={"email": payload.email, "reason": "invalid_credentials"},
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
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials"
            )
        if user.disabled or not user.is_active:
            log.warning(
                "Login blocked for inactive account",
                extra={"user_id": str(user.id), "email": user.email},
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
                status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled"
            )

        access_token = create_access_token(
            subject=str(user.id), email=user.email, role=user.role.value
        )
        refresh_info = create_refresh_token(
            subject=str(user.id), email=user.email, role=user.role.value
        )
        _store_refresh_token(
            db,
            refresh_info["token"],
            user.id,
            refresh_info["jti"],
            refresh_info["expires_at"],
        )

    log.info("User login successful", extra={"user_id": str(user.id), "email": user.email})
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_info["token"],
    )


@router.post("/refresh", response_model=TokenResponse)
def refresh(payload: RefreshRequest) -> TokenResponse:
    """Rotate refresh tokens and issue a new access token.

    Args:
        payload (RefreshRequest): Request containing the current refresh token.

    Returns:
        TokenResponse: Newly minted access token and rotated refresh token.
    """

    settings = ConfigMapper.get()
    with get_db(settings.database_uri) as db:
        try:
            token_payload = decode_token(payload.refresh_token)
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired refresh token",
            )

        if token_payload.get("type") != "refresh":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Wrong token type"
            )

        try:
            user_id = UUID(token_payload.get("sub"))
        except (TypeError, ValueError):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid subject"
            )

        jti = token_payload.get("jti")
        email = token_payload.get("email")

        old_rt = (
            db.query(RefreshToken)
            .filter(RefreshToken.jti == jti, RefreshToken.user_id == user_id)
            .first()
        )
        if not old_rt or old_rt.revoked:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Refresh token revoked or unknown",
            )

        if old_rt.token_hash != hash_token(payload.refresh_token):
            old_rt.revoked = True
            db.add(old_rt)
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Invalid refresh token"
            )

        user = db.query(User).filter(User.id == user_id, User.is_active == True).first()
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
            )

        access_token, new_refresh = _rotate_refresh_token(
            db, old_rt, user_id, email, user.role
        )

    log.info(
        "Refresh token exchanged",
        extra={"user_id": str(user_id), "old_jti": jti},
    )
    return TokenResponse(access_token=access_token, refresh_token=new_refresh)


@router.post("/forgot-password", response_model=MessageResponse)
def forgot_password(payload: ForgotPasswordRequest, request: Request) -> MessageResponse:
    """Initiate a password reset email without revealing account existence.

    Args:
        payload (ForgotPasswordRequest): Payload containing the target email.

    Returns:
        MessageResponse: Confirmation that the reset flow was triggered.
    """

    settings = ConfigMapper.get()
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

    audit_user_id = None

    with get_db(settings.database_uri) as db:
        user = db.query(User).filter(User.email == canonical_email).first()
        if not user:
            log.debug(
                "Password reset requested for unknown account",
                extra={"email": payload.email},
            )
            record_audit_event(
                AuditEventType.AUTH_PASSWORD_RESET_REQUEST,
                principal_email=canonical_email,
                ip_address=client_host,
                user_agent=user_agent,
                success=False,
                details={"user_exists": False},
            )
            return MessageResponse(message="Reset link sent if email exists")

        token = create_reset_token(subject=str(user.id), email=user.email)
        reset_link = f"https://frontend-app/reset-password?token={token}"
        subject = "Password Reset Request"
        body = (
            f"<p>Hello {user.email},</p>"
            "<p>You requested a password reset. Click the link below to set a new password:</p>"
            f"<p><a href=\"{reset_link}\">Reset Password</a></p>"
            "<p>This link will expire in 30 minutes.</p>"
        )
        send_email(user.email, subject, body)
        audit_user_id = user.id

    record_audit_event(
        AuditEventType.AUTH_PASSWORD_RESET_REQUEST,
        principal_id=audit_user_id,
        principal_email=canonical_email,
        ip_address=client_host,
        user_agent=user_agent,
        success=True,
        details={"user_exists": True},
    )
    log.info("Password reset email queued", extra={"user_id": str(audit_user_id)})
    return MessageResponse(message="Reset link sent if email exists")


@router.post("/reset-password", response_model=MessageResponse)
def reset_password(payload: ResetPasswordRequest, request: Request) -> MessageResponse:
    """Reset password using a previously issued reset token.

    Args:
        payload (ResetPasswordRequest): Token and new password details.

    Returns:
        MessageResponse: Success message once the password is updated.
    """

    try:
        enforce_password_policy(payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    settings = ConfigMapper.get()
    client_host = request.client.host if request.client else "unknown"
    user_agent = request.headers.get("user-agent")

    reset_principal_email = None

    with get_db(settings.database_uri) as db:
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
                detail="Invalid or expired reset token",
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
                detail="Invalid token type",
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
                detail="Invalid token subject",
            )

        token_email = token_payload.get("email")

        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            record_audit_event(
                AuditEventType.AUTH_PASSWORD_RESET_FAILURE,
                principal_email=token_email or "unknown",
                ip_address=client_host,
                user_agent=user_agent,
                success=False,
                details={"reason": "user_not_found"},
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
            )

        user.password_hash = hash_password(payload.new_password)
        db.add(user)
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
    log.info("Password reset completed", extra={"user_id": str(user_id)})
    return MessageResponse(message="Password updated")
