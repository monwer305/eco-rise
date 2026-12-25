from __future__ import annotations

import os

from pydantic import Field

from eco_common.config import SettingsManager
from eco_common.observability import ObservabilitySettings
from app.logging_config import get_logger

log = get_logger(__name__)


class Settings(ObservabilitySettings):  # + METRICS_PORT, SENTRY_* (eco_common.observability)
    ENVIRONMENT: str = "local"
    DEBUG: bool = False
    # Largest request body, in bytes; 413 above (eco_common.body_limit).
    MAX_BODY_BYTES: int = Field(default=1024 * 1024, ge=1)

    APP_NAME: str = "Activity Service"
    API_V1_PREFIX: str = "/activities"

    DATABASE_URL: str
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 10
    DB_POOL_TIMEOUT: int = 30
    DB_POOL_RECYCLE: int = 3600
    AUTH_SERVICE_URL: str
    LEADERBOARD_SERVICE_URL: str
    # Shared with leaderboard- and auth-service: sent as X-Internal-Secret on the HTTP award path,
    # and checked on /internal/... (empty: every internal call is refused).
    INTERNAL_SECRET: str = ""

    RATE_LIMIT_SUBMISSION_PER_MINUTE: int = 1
    RATE_LIMIT_SUBMISSION_WINDOW_SECONDS: int = 60
    RATE_LIMIT_REDIS_URL: str | None = None
    RABBITMQ_URL: str | None = None
    RABBITMQ_EXCHANGE: str = "eco.events"
    RABBITMQ_ROUTING_KEY: str = "activity.logged"  # ADR 0010 step 2; the leaderboard binds both keys
    # Award outbox: how often the worker looks for unsent awards, how many per run, and the
    # longest wait between retries of one award (it doubles from OUTBOX_POLL_SECONDS).
    OUTBOX_WORKER_ENABLED: bool = True
    OUTBOX_POLL_SECONDS: float = 5.0
    OUTBOX_BATCH_SIZE: int = 100
    OUTBOX_RETRY_MAX_SECONDS: float = 300.0
    REQUEST_TIMEOUT_SECONDS: float = 10.0

    class Config:
        extra = "ignore"


_settings_manager = SettingsManager(Settings)


class ConfigMapper:
    @classmethod
    def set(cls, config_path: str | None = None) -> None:
        path = config_path or os.getenv("CONFIG_FILE")
        _settings_manager.set(path)
        log.info(
            "Configuration reloaded",
            extra={"config_path": path or "config.yml"},
        )

    @classmethod
    def get(cls) -> Settings:
        return _settings_manager.get()
