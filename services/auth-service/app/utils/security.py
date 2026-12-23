from __future__ import annotations

import base64
import hmac
from hashlib import sha256

from passlib.context import CryptContext

from app.config_utils import ConfigMapper

# Use bcrypt for password hashing to align with broad ecosystem support.
pwd_ctx = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    """Hash a plaintext password with the configured bcrypt context.

    Args:
        password (str): Plaintext password provided by the user.

    Returns:
        str: The hashed password including salt and algorithm metadata.
    """
    return pwd_ctx.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Validate that a plaintext password matches its stored hash.

    Args:
        plain_password (str): Password supplied by the user.
        hashed_password (str): Persisted bcrypt hash retrieved from storage.

    Returns:
        bool: ``True`` when the password matches, otherwise ``False``.
    """
    return pwd_ctx.verify(plain_password, hashed_password)


# Domain separation: this digest of a password hash is never comparable to any other one.
_PASSWORD_FINGERPRINT_CONTEXT = b"ecorise:reset-token:password-version:"


def password_fingerprint(password_hash: str | None) -> str | None:
    """A short fingerprint of the stored password hash, for the reset token's ``pwv`` claim.

    It changes whenever the password does (a new bcrypt hash has a new salt), which is what makes
    a reset link work once: after a reset, or any other password change, every earlier link's
    ``pwv`` no longer matches. 16 bytes of SHA-256 over an already salted, slow hash reveal
    nothing usable about the password. ``None`` for an account without a password hash: no
    reset token can match it.
    """
    if not password_hash:
        return None
    digest = sha256(_PASSWORD_FINGERPRINT_CONTEXT + password_hash.encode()).digest()[:16]
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def password_fingerprint_matches(claim: object, password_hash: str | None) -> bool:
    """True only if ``claim`` (a token's ``pwv``) is the current hash's fingerprint.

    Constant-time; a missing or non-string claim, or a missing hash, never matches.
    """
    expected = password_fingerprint(password_hash)
    if expected is None or not isinstance(claim, str):
        return False
    return hmac.compare_digest(claim.encode(), expected.encode())


def hash_token(token: str) -> str:
    """Hash a token value for secure lookup without storing the original.

    Args:
        token (str): Raw token string (for example, refresh token).

    Returns:
        str: Hex-encoded SHA-256 digest of the token.
    """
    return sha256(token.encode("utf-8")).hexdigest()


def enforce_password_policy(password: str) -> None:
    """Validate that a password meets baseline strength requirements.

    Args:
        password (str): Candidate password to evaluate.

    Raises:
        ValueError: If the password violates length, character variety, or
            symbol requirements.
    """

    settings = ConfigMapper.get()

    if len(password) < settings.PASSWORD_MIN_LENGTH:
        raise ValueError(
            f"Password must be at least {settings.PASSWORD_MIN_LENGTH} characters long."
        )

    has_upper = any(ch.isupper() for ch in password)
    has_lower = any(ch.islower() for ch in password)
    has_digit = any(ch.isdigit() for ch in password)
    has_symbol = any(not ch.isalnum() for ch in password)

    if settings.PASSWORD_REQUIRE_UPPER and not has_upper:
        raise ValueError("Password must include at least one uppercase letter.")
    if settings.PASSWORD_REQUIRE_LOWER and not has_lower:
        raise ValueError("Password must include at least one lowercase letter.")
    if settings.PASSWORD_REQUIRE_NUMBER and not has_digit:
        raise ValueError("Password must include at least one number.")
    if settings.PASSWORD_REQUIRE_SYMBOL and not has_symbol:
        raise ValueError("Password must include at least one symbol.")
