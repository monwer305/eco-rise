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

    DATABASE_URL: str
    REDIS_URL: str | None = None
    AUTH_PUBLIC_KEY_PATH: str
    INTERNAL_SECRET: str = ""
    # Privacy (app/services/profiles.py): who on a leaderboard page may be named. Unset or
    # unreachable auth-service = everyone shown anonymously.
    AUTH_SERVICE_URL: str | None = None
    PROFILE_LOOKUP_TIMEOUT_SECONDS: float = 1.0
    PROFILE_CACHE_SECONDS: int = 30
    # Community amounts (logs, impact, goal progress) and /community/recent groups show only with
    # this many different people behind them. Of two, each could work out the other's (ADR 0016).
    COMMUNITY_MIN_PEOPLE: int = Field(default=3, ge=3)
    # Circles (ADR 0013): off = every circles route is an unknown route. Export and account
    # deletion cover circles whatever this says.
    CIRCLES_ENABLED: bool = False
    # The catalogue, asked when a circle's challenge is created; unset = that is a 503.
    ACTIVITY_SERVICE_URL: str | None = None

    CACHE_TTL_SECONDS: int = 60
    LEADERBOARD_PAGE_SIZE: int = 50
    REQUEST_TIMEOUT_SECONDS: float = 10.0
    RABBITMQ_URL: str | None = None
    RABBITMQ_EXCHANGE: str = "eco.events"
    RABBITMQ_QUEUE: str = "leaderboard_queue"
    RABBITMQ_ROUTING_KEY: str = "activity.completed"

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
