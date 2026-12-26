from __future__ import annotations

import base64
import hmac
import secrets
from hashlib import sha256

from fastapi import HTTPException, status
from passlib.context import CryptContext

from eco_common.errors import api_error

from app.config_utils import ConfigMapper

# Use bcrypt for password hashing to align with broad ecosystem support.
pwd_ctx = CryptContext(schemes=["bcrypt"], deprecated="auto")
# Nobody's password, made once at start: verified when there is no real hash, so that an unknown
# email costs a login as much time as a wrong password (known issue #64).
_NO_ACCOUNT_HASH = pwd_ctx.hash(secrets.token_urlsafe(32))


# bcrypt uses only the first 72 bytes of a password: the policy refuses longer new passwords
# (published as max_bytes), so two different passwords can never both work.
PASSWORD_MAX_BYTES = 72
# Hard cap on any password value before hashing or verifying (passlib raises past 4096 bytes,
# and bcrypt is slow): 1024 characters are at most 4096 UTF-8 bytes. Longer: refused as wrong.
PASSWORD_MAX_CHARS = 1024


def _bcrypt_can_take(password: str) -> bool:
    """False with a NUL or half a surrogate pair (JSON allows both): hashing those raises."""
    try:
        password.encode()
    except UnicodeEncodeError:
        return False
    return "\0" not in password


def hash_password(password: str) -> str:
    """Hash a plaintext password with the configured bcrypt context (after the policy, which
    keeps it within PASSWORD_MAX_BYTES; longer values are refused here too, never truncated).

    Args:
        password (str): Plaintext password provided by the user.

    Returns:
        str: The hashed password including salt and algorithm metadata.
    """
    if len(password.encode()) > PASSWORD_MAX_BYTES:
        raise ValueError("password longer than bcrypt's 72 bytes")
    return pwd_ctx.hash(password)


def verify_password(plain_password: str, hashed_password: str | None) -> bool:
    """Validate that a plaintext password matches its stored hash.

    Args:
        plain_password (str): Password supplied by the user.
        hashed_password (str | None): Persisted bcrypt hash retrieved from storage. None (no such
            account) or not a bcrypt hash: always False, after the same work.

    Returns:
        bool: ``True`` when the password matches, otherwise ``False``.
    """
    if len(plain_password) > PASSWORD_MAX_CHARS:
        # Never hand passlib an unbounded value (it raises past 4096 bytes); nobody's password
        # is that long, so it's simply wrong: the caller answers with its usual generic error.
        return False
    if not _bcrypt_can_take(plain_password):
        return False  # so it's nobody's password
    if not hashed_password or not pwd_ctx.identify(hashed_password):
        pwd_ctx.verify(plain_password, _NO_ACCOUNT_HASH)
        return False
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
    """The password misses some rules of the policy: ``unmet`` names them (``min_length``,
    ``max_bytes``, ``characters`` and ``PASSWORD_RULES``), the message lists them in words. Never contains the
    password."""

    def __init__(self, unmet: list[str], min_length: int) -> None:
        self.unmet = unmet
        parts = [f"at least {min_length} characters"] if "min_length" in unmet else []
        if "max_bytes" in unmet:
            parts.append(f"at most {PASSWORD_MAX_BYTES} bytes (72 letters or digits; fewer with accents or emoji)")
        if "characters" in unmet:
            parts.append("different characters (one of them can't be used in a password)")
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
    """Which rules ``password`` misses: ``min_length``, ``max_bytes`` and/or names from
    ``PASSWORD_RULES``. A value over PASSWORD_MAX_CHARS is only ever ``max_bytes``, and one that
    bcrypt can't take only ``characters``."""
    settings = ConfigMapper.get()
    if len(password) > PASSWORD_MAX_CHARS:
        return ["max_bytes"]  # don't scan a huge value; it fails anyway
    if not _bcrypt_can_take(password):
        return ["characters"]
    unmet = ["min_length"] if len(password) < settings.PASSWORD_MIN_LENGTH else []
    if len(password.encode()) > PASSWORD_MAX_BYTES:
        unmet.append("max_bytes")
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


_EMAIL_REF_CONTEXT = b"ecorise:log-email-ref:v1"


def email_log_ref(email: str | None) -> str | None:
    """A short keyed hash of an email address, to correlate log lines without logging the
    address (known issue #14). Use the user id instead whenever the account is known.

    HMAC-SHA256 with a key derived from ``INTERNAL_SECRET``, so nobody without the secret can test guesses
    against it; ``None`` (log nothing) without a secret or an address. 12 hex characters.
    """
    if not email:
        return None
    try:
        secret = ConfigMapper.get().INTERNAL_SECRET
    except RuntimeError:
        return None
    if not secret:
        return None
    # A key derived for this use only, never the raw shared secret.
    key = hmac.new(secret.encode(), _EMAIL_REF_CONTEXT, sha256).digest()
    return hmac.new(key, email.strip().lower().encode(), sha256).hexdigest()[:12]
