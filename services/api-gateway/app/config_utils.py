from __future__ import annotations

import os

from pydantic import HttpUrl

from eco_common.config import SettingsManager
from eco_common.observability import ObservabilitySettings
from eco_common.logging import get_logger

log = get_logger(__name__)


class Settings(ObservabilitySettings):  # + METRICS_PORT, SENTRY_* (eco_common.observability)
    APP_NAME: str = "EcoRise API Gateway"
    DEBUG: bool = False

    AUTH_SERVICE_URL: HttpUrl
    ACTIVITY_SERVICE_URL: HttpUrl
    LEADERBOARD_SERVICE_URL: HttpUrl

    REQUEST_TIMEOUT_SECONDS: float = 10.0
    # Connection pool per downstream service (kept open between requests).
    MAX_CONNECTIONS_PER_SERVICE: int = 100

    # Health endpoints of the downstream services, checked by GET /health/ready.
    AUTH_HEALTH_PATH: str = "/status"
    ACTIVITY_HEALTH_PATH: str = "/health"
    LEADERBOARD_HEALTH_PATH: str = "/health"
    READINESS_TIMEOUT_SECONDS: float = 2.0
    # "You and N others" after logging: a best-effort extra call; logging never waits longer.
    TOGETHER_TIMEOUT_SECONDS: float = 1.0

    # Browser origins allowed to call the gateway (CORS). Empty: CORS disabled.
    CORS_ALLOW_ORIGINS: list[str] = []

    class Config:
        extra = "ignore"


_settings_manager = SettingsManager(Settings)


class ConfigMapper:
    @classmethod
    def set(cls, config_path: str | None = None) -> None:
        path = config_path or os.getenv("CONFIG_FILE")
        settings = _settings_manager.set(path)
        log.info(
            "Configuration loaded",
            extra={"config_path": path or "config.yml"},
        )
        return settings

    @classmethod
    def get(cls) -> Settings:
        return _settings_manager.get()
