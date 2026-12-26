from __future__ import annotations

import os

from pydantic import Field

from eco_common.config import SettingsManager
from eco_common.observability import ObservabilitySettings
from app.logging_config import get_logger

log = get_logger(__name__)


class Settings(ObservabilitySettings):  # + METRICS_PORT, SENTRY_* (eco_common.observability)
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str
    POSTGRES_HOST: str
    POSTGRES_PORT: int
    POSTGRES_DB: str

    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 10
    DB_POOL_TIMEOUT: int = 30
    DB_POOL_RECYCLE: int = 3600
    # GET /health/ready: longest the database check may take (statement timeout and wait).
    HEALTH_DB_TIMEOUT_SECONDS: float = 2.0

    JWT_PRIVATE_KEY_PATH: str
    JWT_PUBLIC_KEY_PATH: str
    JWT_KEY_ID: str
    JWT_ISSUER: str | None = None
    ACCESS_TOKEN_EXPIRES_MIN: int
    REFRESH_TOKEN_EXPIRES_DAYS: int
    # Presenting a refresh token this long after it was exchanged ends its session (ADR 0008).
    # Sooner is a plain 401: the app's request timeout is 15 s, and browser tabs without Web
    # Locks can race. 0: no grace.
    REFRESH_REUSE_GRACE_SECONDS: int = Field(default=30, ge=0)

    APP_HOST: str
    APP_PORT: int
    # Largest request body, in bytes; 413 above (eco_common.body_limit).
    MAX_BODY_BYTES: int = Field(default=1024 * 1024, ge=1)

    SMTP_HOST: str
    SMTP_PORT: int
    SMTP_USER: str
    SMTP_PASSWORD: str
    SMTP_FROM: str
    SMTP_USE_TLS: bool = True
    SMTP_USE_AUTH: bool = True
    # Connect and every SMTP command; a stalled server must not hold a worker thread for long.
    SMTP_TIMEOUT_SECONDS: float = 10.0

    SUPER_ADMIN_EMAIL: str
    SUPER_ADMIN_PASSWORD: str

    # Never below 8 (refused at startup); bcrypt's 72-byte limit is the fixed maximum
    # (app/utils/security.py PASSWORD_MAX_BYTES).
    PASSWORD_MIN_LENGTH: int = Field(default=8, ge=8, le=72)
    PASSWORD_REQUIRE_UPPER: bool = True
    PASSWORD_REQUIRE_LOWER: bool = True
    PASSWORD_REQUIRE_NUMBER: bool = True
    PASSWORD_REQUIRE_SYMBOL: bool = True
    ALLOWED_EMAIL_DOMAINS: list[str] = Field(default_factory=list)

    # Rate limits: shared by every process in Redis; unset or down: counted in each process.
    REDIS_URL: str | None = None
    # Shared with community-service, which asks /internal/users/profiles for names to show
    INTERNAL_SECRET: str = ""
    RATE_LIMIT_LOGIN_REQUESTS: int = 5
    RATE_LIMIT_LOGIN_WINDOW_SECONDS: int = 60
    RATE_LIMIT_FORGOT_PASSWORD_REQUESTS: int = 3
    RATE_LIMIT_FORGOT_PASSWORD_WINDOW_SECONDS: int = 900

    # Links in emails point at the app (web), e.g. {APP_URL}/verify-email?token=...
    APP_URL: str = "http://localhost:8081"
    EMAIL_VERIFICATION_EXPIRES_HOURS: int = 48
    # Off by default (light trust): unverified people can use the app. On: login needs it.
    REQUIRE_VERIFIED_EMAIL: bool = False
    RATE_LIMIT_VERIFICATION_EMAIL_REQUESTS: int = 3
    RATE_LIMIT_VERIFICATION_EMAIL_WINDOW_SECONDS: int = 900
    # Also per address alone, so rotating IPs can't flood one inbox
    RATE_LIMIT_VERIFICATION_EMAIL_PER_ADDRESS: int = 5

    # Account deletion (ADR 0007): after deleting an account, the worker asks these services to
    # delete the person's data there (DELETE /internal/users/{id}, with INTERNAL_SECRET) until
    # both have. Unset: nothing is sent and deletions wait in the outbox (AccountDeletionsStuck).
    ACTIVITY_SERVICE_URL: str | None = None
    LEADERBOARD_SERVICE_URL: str | None = None
    ACCOUNT_DELETION_WORKER_ENABLED: bool = True
    ACCOUNT_DELETION_POLL_SECONDS: float = 10.0
    ACCOUNT_DELETION_BATCH_SIZE: int = 50
    # Longest wait between retries of one deletion (it doubles from ACCOUNT_DELETION_POLL_SECONDS)
    ACCOUNT_DELETION_RETRY_MAX_SECONDS: float = 600.0
    ACCOUNT_DELETION_TIMEOUT_SECONDS: float = 10.0

    # Profile pictures (ADR 0009): S3-compatible object storage (SeaweedFS locally). Off unless both
    # AVATAR_BUCKET and AVATAR_PUBLIC_BASE_URL are set (uploads are then 503). The bucket must
    # allow anonymous reads of avatars/ only; pictures are served from
    # AVATAR_PUBLIC_BASE_URL/avatars/<user_id>/<uuid>.webp.
    AVATAR_BUCKET: str | None = None
    AVATAR_PUBLIC_BASE_URL: str = ""  # e.g. http://localhost:8333/ecorise-avatars
    AVATAR_STORAGE_ENDPOINT_URL: str | None = None  # unset: AWS S3 itself
    AVATAR_STORAGE_REGION: str = "us-east-1"
    # Unset: boto3's own credential chain (e.g. an instance role). Secrets: never in config files.
    AVATAR_STORAGE_ACCESS_KEY_ID: str | None = None
    AVATAR_STORAGE_SECRET_ACCESS_KEY: str | None = None
    AVATAR_STORAGE_TIMEOUT_SECONDS: float = 5.0
    AVATAR_MAX_BYTES: int = 2 * 1024 * 1024  # the upload as sent (the gateway refuses a bit above)
    # width x height from the header, before decoding. 4096x4096: every phone's default photo
    # (12 MP, 4032x3024) fits; a decoded RGBA picture at the cap is 64 MiB (ADR 0009, memory).
    AVATAR_MAX_PIXELS: int = 16_777_216
    # PNG and WebP are decoded at full size (JPEGs at 1/8 scale, so the cap above costs them
    # ~2 MiB): their own lower cap, 3072x3072 = 36 MiB decoded RGBA, keeps two at once (plus
    # the app) well inside a 384Mi pod (ADR 0009). Screenshots and exported PNGs fit.
    AVATAR_MAX_PIXELS_FULL_DECODE: int = 9_437_184
    # Pictures decoded at once per process (each up to ~64 MiB at the cap); others wait up to
    # AVATAR_BUSY_TIMEOUT_SECONDS for a slot, then get 503 avatars_busy.
    AVATAR_MAX_CONCURRENT: int = 2
    AVATAR_BUSY_TIMEOUT_SECONDS: float = 5.0
    # Uploads per person per window (429 above).
    AVATAR_UPLOAD_RATE_LIMIT: int = 10
    AVATAR_UPLOAD_RATE_WINDOW_SECONDS: int = 3600

    @property
    def database_uri(self) -> str:
        return (
            f"postgresql+psycopg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )


_settings_manager = SettingsManager(Settings)


class ConfigMapper:
    """Wrapper around SettingsManager with optional override hook for tests."""

    _instance: "ConfigMapper" | None = None

    def __init__(self) -> None:
        self._settings: Settings | None = None

    @classmethod
    def _ensure_instance(cls) -> "ConfigMapper":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @classmethod
    def _get_override(cls) -> Settings | None:
        instance = cls._instance
        if instance is None:
            return None
        override = getattr(instance, "_settings", None)
        return override

    @classmethod
    def set(cls, config_path: str | None = None) -> None:
        override = cls._get_override()
        if override is not None and config_path is None:
            _settings_manager._settings = override  # type: ignore[attr-defined]
            log.info(
                "Configuration reloaded from override",
                extra={"config_path": "override"},
            )
            return

        path = config_path or os.getenv("CONFIG_FILE")
        settings = _settings_manager.set(path)
        cls._ensure_instance()._settings = settings
        log.info(
            "Configuration reloaded",
            extra={"config_path": path or "config.yml"},
        )

    @classmethod
    def get(cls) -> Settings:
        override = cls._get_override()
        if override is not None:
            return override

        settings = _settings_manager.get()
        cls._ensure_instance()._settings = settings
        return settings


def get_settings() -> Settings:
    """FastAPI dependency hook for retrieving current settings."""

    return ConfigMapper.get()
