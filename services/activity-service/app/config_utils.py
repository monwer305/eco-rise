from __future__ import annotations

import os

from urllib.parse import urlparse, urlunparse

from pydantic import BaseModel, model_validator
from sqlalchemy.engine.url import URL, make_url

from eco_common.config import SettingsManager
from app.logging_config import get_logger

# pylint: disable=invalid-name

log = get_logger(__name__)


class Settings(BaseModel):
    ENVIRONMENT: str = "local"
    DEBUG: bool = False

    APP_NAME: str = "Activity Service"
    API_V1_PREFIX: str = "/activities"

    DATABASE_URL: str
    DATABASE_HOST: str | None = None
    DATABASE_PORT: int | None = None
    DATABASE_USER: str | None = None
    DATABASE_PASSWORD: str | None = None
    DATABASE_NAME: str | None = None
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 10
    DB_POOL_TIMEOUT: int = 30
    DB_POOL_RECYCLE: int = 3600
    AUTH_SERVICE_URL: str
    LEADERBOARD_SERVICE_URL: str

    RATE_LIMIT_SUBMISSION_PER_MINUTE: int = 1
    RATE_LIMIT_SUBMISSION_WINDOW_SECONDS: int = 60
    RATE_LIMIT_REDIS_URL: str | None = None
    RATE_LIMIT_REDIS_HOST: str | None = None
    RATE_LIMIT_REDIS_PORT: int | None = None
    RATE_LIMIT_REDIS_DB: int | None = None
    RABBITMQ_URL: str | None = None
    RABBITMQ_HOST: str | None = None
    RABBITMQ_PORT: int | None = None
    RABBITMQ_USER: str | None = None
    RABBITMQ_PASSWORD: str | None = None
    RABBITMQ_EXCHANGE: str = "eco.events"
    RABBITMQ_ROUTING_KEY: str = "activity.completed"
    REQUEST_TIMEOUT_SECONDS: float = 10.0

    class Config:
        extra = "ignore"

    @model_validator(mode="after")
    def apply_overrides(self) -> "Settings":
        if any(
            value is not None
            for value in (
                self.DATABASE_HOST,
                self.DATABASE_PORT,
                self.DATABASE_USER,
                self.DATABASE_PASSWORD,
                self.DATABASE_NAME,
            )
        ):
            self.DATABASE_URL = self._override_database_url()

        if any(
            value is not None
            for value in (
                self.RATE_LIMIT_REDIS_HOST,
                self.RATE_LIMIT_REDIS_PORT,
                self.RATE_LIMIT_REDIS_DB,
            )
        ):
            self.RATE_LIMIT_REDIS_URL = self._override_redis_url()

        if any(
            value is not None
            for value in (
                self.RABBITMQ_HOST,
                self.RABBITMQ_PORT,
                self.RABBITMQ_USER,
                self.RABBITMQ_PASSWORD,
            )
        ):
            self.RABBITMQ_URL = self._override_rabbitmq_url()

        return self

    def _override_database_url(self) -> str:
        base_url = self.DATABASE_URL or "postgresql+psycopg:///:5432/"
        sa_url: URL = make_url(base_url)
        if self.DATABASE_HOST is not None:
            sa_url = sa_url.set(host=self.DATABASE_HOST)
        if self.DATABASE_PORT is not None:
            sa_url = sa_url.set(port=self.DATABASE_PORT)
        if self.DATABASE_USER is not None:
            sa_url = sa_url.set(username=self.DATABASE_USER)
        if self.DATABASE_PASSWORD is not None:
            sa_url = sa_url.set(password=self.DATABASE_PASSWORD)
        if self.DATABASE_NAME is not None:
            sa_url = sa_url.set(database=self.DATABASE_NAME)
        return str(sa_url)

    def _override_redis_url(self) -> str:
        base_url = self.RATE_LIMIT_REDIS_URL or "redis://localhost:6379/0"
        parsed = urlparse(base_url)
        host = self.RATE_LIMIT_REDIS_HOST or parsed.hostname or "localhost"
        port = self.RATE_LIMIT_REDIS_PORT or parsed.port or 6379
        db = self.RATE_LIMIT_REDIS_DB
        if db is None:
            path = parsed.path.lstrip("/") or "0"
            db = int(path)
        netloc = host
        if port:
            netloc = f"{host}:{port}"
        if parsed.username:
            credentials = parsed.username
            if parsed.password:
                credentials = f"{credentials}:{parsed.password}"
            netloc = f"{credentials}@{netloc}"
        new_path = f"/{db}"
        return urlunparse(parsed._replace(netloc=netloc, path=new_path))

    def _override_rabbitmq_url(self) -> str:
        base_url = self.RABBITMQ_URL or "amqp://guest:guest@localhost:5672/"
        parsed = urlparse(base_url)
        host = self.RABBITMQ_HOST or parsed.hostname or "localhost"
        port = self.RABBITMQ_PORT or parsed.port or 5672
        username = self.RABBITMQ_USER if self.RABBITMQ_USER is not None else parsed.username or "guest"
        password = self.RABBITMQ_PASSWORD if self.RABBITMQ_PASSWORD is not None else parsed.password or "guest"
        credentials = ""
        if username:
            credentials = username
            if password:
                credentials = f"{username}:{password}"
        netloc = host
        if port:
            netloc = f"{host}:{port}"
        if credentials:
            netloc = f"{credentials}@{netloc}"
        return urlunparse(parsed._replace(netloc=netloc))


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
