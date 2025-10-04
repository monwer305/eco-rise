from __future__ import annotations

import os
import threading

import yaml
from pydantic import BaseModel, Field

from app.logging_config import get_logger


log = get_logger(__name__)


class Settings(BaseModel):
    POSTGRES_USER: str
    POSTGRES_PASSWORD: str
    POSTGRES_HOST: str
    POSTGRES_PORT: int
    POSTGRES_DB: str

    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 10
    DB_POOL_TIMEOUT: int = 30
    DB_POOL_RECYCLE: int = 3600

    JWT_PRIVATE_KEY_PATH: str
    JWT_PUBLIC_KEY_PATH: str
    JWT_KEY_ID: str
    JWT_ISSUER: str | None = None
    ACCESS_TOKEN_EXPIRES_MIN: int
    REFRESH_TOKEN_EXPIRES_DAYS: int

    APP_HOST: str
    APP_PORT: int

    SMTP_HOST: str
    SMTP_PORT: int
    SMTP_USER: str
    SMTP_PASSWORD: str
    SMTP_FROM: str

    SUPER_ADMIN_EMAIL: str
    SUPER_ADMIN_PASSWORD: str

    PASSWORD_MIN_LENGTH: int = 8
    PASSWORD_REQUIRE_UPPER: bool = True
    PASSWORD_REQUIRE_LOWER: bool = True
    PASSWORD_REQUIRE_NUMBER: bool = True
    PASSWORD_REQUIRE_SYMBOL: bool = True
    ALLOWED_EMAIL_DOMAINS: list[str] = Field(default_factory=list)

    @property
    def database_uri(self) -> str:
        """Build the SQLAlchemy-compatible database URI.

        Returns:
            str: A fully qualified SQLAlchemy connection string for PostgreSQL.
        """
        return (
            f"postgresql+psycopg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )


def get_settings(config_path: str) -> Settings:
    """Load settings from a YAML configuration file.

    Args:
        config_path (str): Absolute or relative path to the configuration file.

    Returns:
        Settings: Parsed application settings derived from the file content.

    Raises:
        RuntimeError: If the YAML file cannot be read or parsed.
        ValueError: If the file extension is not `.yml` or `.yaml`.
    """
    if config_path.endswith(".yml") or config_path.endswith(".yaml"):
        try:
            log.info("Loading configuration", extra={"config_path": config_path})
            with open(config_path, "r") as f:
                config_data = yaml.safe_load(f)
                settings = Settings(**config_data)
                env_overrides: dict[str, object] = {}
                for field_name, field_info in Settings.model_fields.items():
                    env_val = os.getenv(field_name)
                    if env_val is None:
                        continue
                    if field_info.annotation in (list[str], list[str | None]):
                        env_overrides[field_name] = [
                            item.strip() for item in env_val.split(",") if item.strip()
                        ]
                    else:
                        env_overrides[field_name] = env_val

                if env_overrides:
                    settings = Settings(
                        **settings.model_dump(),
                        **env_overrides,
                    )
                    log.info(
                        "Configuration overridden from environment",
                        extra={"keys": list(env_overrides.keys())},
                    )
                log.debug("Configuration loaded successfully", extra={"config_keys": list(settings.model_dump().keys())})
                return settings
        except Exception as e:
            raise RuntimeError(f"Error loading config file: {e}")
    else:
        raise ValueError("Unsupported config file format. Use .yml or .yaml")


class ConfigMapper:
    """Singleton config manager.

    Loads and stores app settings once. Supports reloading safely.
    Thread-safe initialization.
    """

    _instance: "ConfigMapper" | None = None
    _lock = threading.Lock()

    def __new__(cls):
        """Create or return the singleton configuration mapper.

        Returns:
            ConfigMapper: The shared configuration mapper instance.
        """
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    config_path = os.getenv("CONFIG_FILE", "config.yml")
                    settings_obj = get_settings(config_path)
                    cls._instance = super().__new__(cls)
                    cls._instance._settings = settings_obj
        return cls._instance

    @classmethod
    def get(cls) -> Settings:
        """Access the cached settings instance.

        Returns:
            Settings: The application-wide settings object.

        Raises:
            RuntimeError: If the mapper was not initialised prior to access.
        """
        if cls._instance is None:
            raise RuntimeError("ConfigMapper not initialized.")
        return cls._instance._settings

    @classmethod
    def set(cls, config_path: str | None = None) -> None:
        """Reload settings from disk and update the singleton.

        Args:
            config_path (str | None): Explicit path to the configuration file.
                When omitted, the method falls back to the ``CONFIG_FILE``
                environment variable or ``config.yml`` in the project root.
        """
        if not config_path:
            config_path = os.getenv("CONFIG_FILE", "config.yml")

        settings_obj = get_settings(config_path)

        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
            cls._instance._settings = settings_obj
        log.info("Configuration reloaded", extra={"config_path": config_path})
