from __future__ import annotations

import base64
import hmac
from hashlib import sha256

from fastapi import HTTPException, status
from passlib.context import CryptContext

from eco_common.errors import api_error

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


# The rules a password can be asked to meet, by the names GET /auth/password-policy uses.
PASSWORD_RULES = ("upper", "lower", "digit", "symbol")
_RULE_WORDS = {
    "upper": "an uppercase letter",
    "lower": "a lowercase letter",
    "digit": "a number",
    "symbol": "a symbol (anything but a letter or a number, a space too)",
}
_RULE_CHECKS = {
    "upper": str.isupper,
    "lower": str.islower,
    "digit": str.isdigit,
    "symbol": lambda ch: not ch.isalnum(),
}


class WeakPassword(ValueError):
    """The password misses some rules of the policy: ``unmet`` names them (``min_length`` and
    ``PASSWORD_RULES``), the message lists them in words. Never contains the password."""

    def __init__(self, unmet: list[str], min_length: int) -> None:
        self.unmet = unmet
        parts = [f"at least {min_length} characters"] if "min_length" in unmet else []
        parts += [_RULE_WORDS[rule] for rule in PASSWORD_RULES if rule in unmet]
        super().__init__("The password needs " + ", ".join(parts) + ".")


def required_password_rules() -> list[str]:
    """The character rules switched on in the settings, in ``PASSWORD_RULES`` order."""
    settings = ConfigMapper.get()
    enabled = {
        "upper": settings.PASSWORD_REQUIRE_UPPER,
        "lower": settings.PASSWORD_REQUIRE_LOWER,
        "digit": settings.PASSWORD_REQUIRE_NUMBER,
        "symbol": settings.PASSWORD_REQUIRE_SYMBOL,
    }
    return [rule for rule in PASSWORD_RULES if enabled[rule]]


def unmet_password_rules(password: str) -> list[str]:
    """Which rules ``password`` misses: ``min_length`` and/or names from ``PASSWORD_RULES``."""
    settings = ConfigMapper.get()
    unmet = ["min_length"] if len(password) < settings.PASSWORD_MIN_LENGTH else []
    unmet += [rule for rule in required_password_rules() if not any(_RULE_CHECKS[rule](ch) for ch in password)]
    return unmet


def enforce_password_policy(password: str) -> None:
    """Raise ``WeakPassword`` (a ``ValueError``) listing every rule the password misses.

    Exactly the rules ``GET /auth/password-policy`` publishes (``PASSWORD_MIN_LENGTH`` and the
    ``PASSWORD_REQUIRE_*`` settings). Letters and numbers are Unicode-aware (``É`` is
    uppercase, ``٣`` a number); a symbol is any other character, a space included.
    """
    unmet = unmet_password_rules(password)
    if unmet:
        raise WeakPassword(unmet, ConfigMapper.get().PASSWORD_MIN_LENGTH)


WEAK_PASSWORD_CODE = "weak_password"


def weak_password_error(exc: WeakPassword) -> HTTPException:
    """400 ``weak_password``, the message listing what's missing (never the password)."""
    return api_error(status.HTTP_400_BAD_REQUEST, WEAK_PASSWORD_CODE, str(exc))
