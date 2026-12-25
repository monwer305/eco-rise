from __future__ import annotations

import os
import re

from pydantic import Field, HttpUrl, field_validator

from eco_common.config import SettingsManager
from eco_common.observability import ObservabilitySettings
from eco_common.logging import get_logger

log = get_logger(__name__)


# scheme://host[:port], as browsers send it in the Origin header (lowercase scheme and host).
_ORIGIN = re.compile(r"https?://[a-z0-9.-]+(:[0-9]{1,5})?|https?://\[[0-9a-f:.]+\](:[0-9]{1,5})?")


class Settings(ObservabilitySettings):  # + METRICS_PORT, SENTRY_* (eco_common.observability)
    APP_NAME: str = "EcoRise API Gateway"
    DEBUG: bool = False
    # Largest request body, in bytes; 413 above (eco_common.body_limit).
    MAX_BODY_BYTES: int = Field(default=1024 * 1024, ge=1)

    AUTH_SERVICE_URL: HttpUrl
    ACTIVITY_SERVICE_URL: HttpUrl
    LEADERBOARD_SERVICE_URL: HttpUrl

    REQUEST_TIMEOUT_SECONDS: float = 10.0
    # Connection pool per downstream service (kept open between requests).
    MAX_CONNECTIONS_PER_SERVICE: int = 100
    # Idle pooled connections are dropped after this, below uvicorn's 5 s keep-alive, so the
    # gateway doesn't reuse one just as the service closes it (known issue #20).
    UPSTREAM_KEEPALIVE_EXPIRY_SECONDS: float = 2.0

    # Health endpoints of the downstream services, checked by GET /health/ready.
    AUTH_HEALTH_PATH: str = "/health/ready"  # readiness: auth also checks its database
    ACTIVITY_HEALTH_PATH: str = "/health"
    LEADERBOARD_HEALTH_PATH: str = "/health"
    READINESS_TIMEOUT_SECONDS: float = 2.0
    # "You and N others" after logging: a best-effort extra call; logging never waits longer.
    TOGETHER_TIMEOUT_SECONDS: float = 1.0
    # Titles and categories added to the community feed, from activity-service's catalogue
    # (app/services/activity_names.py): kept this long, read with this timeout, at most this many.
    ACTIVITY_NAMES_TTL_SECONDS: float = 60.0
    ACTIVITY_NAMES_TIMEOUT_SECONDS: float = 2.0
    ACTIVITY_NAMES_MAX: int = 2000
    # The community goal (app/services/community_goal.py): one answer kept this long, and the
    # most a log waits for it (goal_contribution) when none is kept.
    COMMUNITY_GOAL_TTL_SECONDS: float = 30.0
    GOAL_CONTRIBUTION_TIMEOUT_SECONDS: float = 1.0
    # Recent activity on Together (app/services/community_recent.py): one list kept this long.
    COMMUNITY_RECENT_TTL_SECONDS: float = 30.0
    # PUT /v1/users/me/avatar: the whole multipart body, refused (413) as soon as it's over this.
    # A little above auth-service's AVATAR_MAX_BYTES (2 MiB), for the multipart framing.
    AVATAR_UPLOAD_MAX_BYTES: int = 2 * 1024 * 1024 + 256 * 1024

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

    @field_validator("CORS_ALLOW_ORIGINS")
    @classmethod
    def _exact_origins(cls, origins: list[str]) -> list[str]:
        """Each entry must be an exact origin, ``scheme://host[:port]``: credentials are allowed,
        so "*" (or a JSON-looking env value like '["*"]', which isn't parsed) refuses to start."""
        for origin in origins:
            if origin == "*":
                raise ValueError('CORS_ALLOW_ORIGINS must list the web app origins explicitly, never "*"')
            if not _ORIGIN.fullmatch(origin):
                raise ValueError(
                    f"CORS_ALLOW_ORIGINS entry {origin!r} is not an origin: use scheme://host[:port], "
                    "lowercase, no path or trailing slash; in an env var, comma-separated without brackets or quotes"
                )
        return origins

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
