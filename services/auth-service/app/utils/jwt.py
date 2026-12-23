from __future__ import annotations

import base64
import datetime
import uuid
from datetime import timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Sequence

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.config_utils import ConfigMapper
from app.enums import UserRole
from app.logging_config import get_logger
from app.utils.security import password_fingerprint

ALGORITHM = "RS256"
LEEWAY_SECONDS = 60
log = get_logger(__name__)


@lru_cache(maxsize=1)
def _private_key_str() -> str:
    """Load the RSA private key contents from disk.

    Returns:
        str: PEM-formatted private key used for signing JWTs.

    Raises:
        RuntimeError: If the key file cannot be read.
    """
    settings = ConfigMapper.get()
    try:
        key = Path(settings.JWT_PRIVATE_KEY_PATH).read_text()
        log.info("JWT private key loaded", extra={"path": settings.JWT_PRIVATE_KEY_PATH})
        return key
    except Exception as exc:
        raise RuntimeError(f"Unable to load JWT private key: {exc}") from exc


@lru_cache(maxsize=1)
def _public_key_str() -> str:
    """Load the RSA public key contents from disk.

    Returns:
        str: PEM-formatted public key used for verifying JWTs.

    Raises:
        RuntimeError: If the key file cannot be read.
    """
    settings = ConfigMapper.get()
    try:
        key = Path(settings.JWT_PUBLIC_KEY_PATH).read_text()
        log.info("JWT public key loaded", extra={"path": settings.JWT_PUBLIC_KEY_PATH})
        return key
    except Exception as exc:
        raise RuntimeError(f"Unable to load JWT public key: {exc}") from exc


@lru_cache(maxsize=1)
def _public_key_obj() -> rsa.RSAPublicKey:
    """Deserialize the cached public key into an RSA object.

    Returns:
        rsa.RSAPublicKey: Public key instance for cryptographic operations.
    """
    return serialization.load_pem_public_key(_public_key_str().encode())


def _token_headers() -> Dict[str, str]:
    """Construct JWT headers, including key identifier when available.

    Returns:
        dict[str, str]: Header values for JWT encoding.
    """
    settings = ConfigMapper.get()
    headers: Dict[str, str] = {"alg": ALGORITHM, "typ": "JWT"}
    if settings.JWT_KEY_ID:
        headers["kid"] = settings.JWT_KEY_ID
    return headers


def _base_claims(subject: str) -> Dict[str, Any]:
    """Generate shared JWT claims for all token types.

    Args:
        subject (str): Identifier of the token subject, typically the user ID.

    Returns:
        dict[str, Any]: Base claims containing ``sub``, ``iat``, and optional issuer.
    """
    now = datetime.datetime.now(timezone.utc)
    claims: Dict[str, Any] = {
        "sub": subject,
        "iat": int(now.timestamp()),
    }
    settings = ConfigMapper.get()
    if settings.JWT_ISSUER:
        claims["iss"] = settings.JWT_ISSUER
    return claims


def create_reset_token(
    subject: str, email: str, password_hash: str | None, expires_minutes: int = 30
) -> str:
    """Issue a short-lived password reset token that works once.

    The ``pwv`` claim is a fingerprint of the user's current password hash
    (``password_fingerprint``): ``/auth/reset-password`` accepts the token only while it still
    matches, so the link stops working once it has been used, or the password changed any other
    way. Only auth-service reads reset tokens; ``pwv`` is not part of the cross-service claims.

    Args:
        subject (str): The user identifier encoded in the token.
        email (str): Email address used for validation during reset.
        password_hash (str | None): The user's stored password hash, as it is now.
        expires_minutes (int, optional): Token lifespan in minutes. Defaults to 30.

    Returns:
        str: Signed JWT representing the reset token.
    """
    now = datetime.datetime.now(timezone.utc)
    exp = now + datetime.timedelta(minutes=expires_minutes)
    payload = _base_claims(subject)
    payload.update(
        {
            "email": email,
            "type": "reset",
            "pwv": password_fingerprint(password_hash),
            "exp": int(exp.timestamp()),
        }
    )
    return jwt.encode(payload, _private_key_str(), algorithm=ALGORITHM, headers=_token_headers())


def create_email_verification_token(subject: str, email: str, expires_hours: int) -> str:
    """Token for the link that proves someone owns ``email``; only valid while it's still theirs."""
    now = datetime.datetime.now(timezone.utc)
    payload = _base_claims(subject)
    payload.update(
        {
            "email": email,
            "type": "verify_email",
            "exp": int((now + datetime.timedelta(hours=expires_hours)).timestamp()),
        }
    )
    return jwt.encode(payload, _private_key_str(), algorithm=ALGORITHM, headers=_token_headers())


def create_access_token(
    subject: str,
    email: str,
    roles: Sequence[UserRole],
    expires_minutes: int | None = None,
) -> str:
    """Generate an access token for authenticated API calls.

    Args:
        subject (str): User identifier to embed in the token.
        email (str): Email address associated with the principal.
        role (str): Current role of the user for authorization checks.
        expires_minutes (int | None): Optional override for token lifetime in minutes.

    Returns:
        str: Signed JWT encoding the access token claims.
    """
    settings = ConfigMapper.get()
    if expires_minutes is None:
        expires_minutes = settings.ACCESS_TOKEN_EXPIRES_MIN
    now = datetime.datetime.now(timezone.utc)
    exp = now + datetime.timedelta(minutes=expires_minutes)
    payload = _base_claims(subject)
    payload.update(
        {
            "email": email,
            "roles": [role.value for role in roles],
            "type": "access",
            "exp": int(exp.timestamp()),
        }
    )
    return jwt.encode(payload, _private_key_str(), algorithm=ALGORITHM, headers=_token_headers())


def create_refresh_token(
    subject: str,
    email: str,
    roles: Sequence[UserRole],
    expires_days: int | None = None,
) -> Dict[str, Any]:
    """Create a refresh token along with metadata required for persistence.

    Args:
        subject (str): User identifier to embed in the token.
        email (str): Email address associated with the principal.
        role (str): Role to include in the refresh token claims.
        expires_days (int | None): Optional override for lifetime in days.

    Returns:
        dict[str, Any]: A dictionary containing the raw ``token``, its ``jti``, and
        the ``expires_at`` timestamp.
    """
    settings = ConfigMapper.get()
    if expires_days is None:
        expires_days = settings.REFRESH_TOKEN_EXPIRES_DAYS
    now = datetime.datetime.now(timezone.utc)
    exp = now + datetime.timedelta(days=expires_days)
    jti = str(uuid.uuid4())
    payload = _base_claims(subject)
    payload.update(
        {
            "email": email,
            "roles": [role.value for role in roles],
            "type": "refresh",
            "exp": int(exp.timestamp()),
            "jti": jti,
        }
    )
    token = jwt.encode(payload, _private_key_str(), algorithm=ALGORITHM, headers=_token_headers())
    return {"token": token, "jti": jti, "expires_at": exp}


def decode_token(token: str) -> Dict[str, Any]:
    """Decode and validate a JWT using the configured public key.

    Args:
        token (str): JWT received from a client or stored token.

    Returns:
        dict[str, Any]: Decoded claims dictionary.
    """
    settings = ConfigMapper.get()
    options = {"verify_aud": False}
    kwargs: Dict[str, Any] = {
        "algorithms": [ALGORITHM],
        "options": options,
        "leeway": LEEWAY_SECONDS,
    }
    if settings.JWT_ISSUER:
        kwargs["issuer"] = settings.JWT_ISSUER
    return jwt.decode(token, _public_key_str(), **kwargs)


def _b64url_uint(value: int) -> str:
    """Encode an unsigned integer into base64url without padding.

    Args:
        value (int): Integer to encode.

    Returns:
        str: Base64url-encoded representation of ``value``.
    """
    byte_length = (value.bit_length() + 7) // 8
    return base64.urlsafe_b64encode(value.to_bytes(byte_length, "big")).rstrip(b"=").decode()


def build_jwks() -> Dict[str, Any]:
    """Produce a JWKS document describing the active signing key.

    Returns:
        dict[str, Any]: JWKS structure compatible with RFC 7517.
    """
    numbers = _public_key_obj().public_numbers()
    settings = ConfigMapper.get()
    jwk = {
        "kty": "RSA",
        "kid": settings.JWT_KEY_ID,
        "use": "sig",
        "alg": ALGORITHM,
        "n": _b64url_uint(numbers.n),
        "e": _b64url_uint(numbers.e),
    }
    return {"keys": [jwk]}
