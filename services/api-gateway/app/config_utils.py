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
    # With origins set, credentials (cookies) are allowed, so "*" is refused at startup.
    CORS_ALLOW_ORIGINS: list[str] = []

    # Web sessions (X-Session-Mode: cookie, ADR 0008): the refresh token travels in this
    # httpOnly cookie instead of the JSON body. Secure must stay true outside local http.
    REFRESH_COOKIE_NAME: str = "ecorise_refresh"
    REFRESH_COOKIE_SECURE: bool = True
    REFRESH_COOKIE_DOMAIN: str | None = None  # none: host-only cookie (safest)
    # Max-Age when the token's own exp claim can't be read (it normally can).
    REFRESH_COOKIE_MAX_AGE_SECONDS: int = 7 * 24 * 3600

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
