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
