"""Reusable configuration helpers for EcoRise services."""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any, Dict, Generic, Type, TypeVar

import yaml
from pydantic import BaseModel

from .logging import get_logger

log = get_logger(__name__)

T = TypeVar("T", bound=BaseModel)


def _resolve_path(config_path: str | None) -> Path:
    candidate = config_path or os.getenv("CONFIG_FILE", "config.yml")
    path = Path(candidate)
    if path.is_absolute() and path.exists():
        return path

    cwd_candidate = Path.cwd() / candidate
    if cwd_candidate.exists():
        return cwd_candidate

    module_candidate = Path(__file__).resolve().parents[2] / candidate
    if module_candidate.exists():
        return module_candidate

    raise FileNotFoundError(f"Configuration file not found: {candidate}")


def _load_yaml(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        raise RuntimeError("Configuration root must be a mapping")
    return data


def _build_overrides(settings_cls: Type[T], raw_values: Dict[str, str]) -> Dict[str, Any]:
    overrides: Dict[str, Any] = {}
    for field_name, field_info in settings_cls.model_fields.items():
        if field_name not in raw_values:
            continue
        raw_value = raw_values[field_name]
        if raw_value is None:
            continue
        if field_info.annotation in (list[str], list[str | None]):
            overrides[field_name] = [
                item.strip() for item in raw_value.split(",") if item.strip()
            ]
        else:
            overrides[field_name] = raw_value
    return overrides


def _gather_environment_values(settings_cls: Type[T]) -> Dict[str, str]:
    env_values: Dict[str, str] = {}
    for field_name in settings_cls.model_fields:
        env_val = os.getenv(field_name)
        if env_val is not None:
            env_values[field_name] = env_val
    return env_values


def _gather_ssm_values() -> Dict[str, str]:
    ssm_path = os.getenv("CONFIG_SSM_PARAMETER_PATH")
    if not ssm_path:
        return {}

    try:
        import boto3
        from botocore.exceptions import BotoCoreError, ClientError
    except ImportError:  # pragma: no cover - optional dependency during local dev.
        return {}

    region = (
        os.getenv("CONFIG_SSM_REGION")
        or os.getenv("AWS_REGION")
        or os.getenv("AWS_DEFAULT_REGION")
    )

    client_kwargs: Dict[str, str] = {}
    if region:
        client_kwargs["region_name"] = region

    try:
        client = boto3.client("ssm", **client_kwargs)
        paginator = client.get_paginator("get_parameters_by_path")
        parameters: Dict[str, str] = {}
        for page in paginator.paginate(
            Path=ssm_path, Recursive=True, WithDecryption=True
        ):
            for param in page.get("Parameters", []):
                name = param.get("Name", "")
                key = name.rsplit("/", 1)[-1].strip()
                if not key:
                    continue
                parameters[key.upper()] = param.get("Value", "")
        return parameters
    except (BotoCoreError, ClientError):
        return {}


def load_settings(settings_cls: Type[T], config_path: str | None = None) -> T:
    path = _resolve_path(config_path)
    log.info("Loading configuration", extra={"config_path": str(path)})
    data = _load_yaml(path)

    secret_values = _gather_ssm_values()
    if secret_values:
        secret_overrides = _build_overrides(settings_cls, secret_values)
        data.update(secret_overrides)
        log.info(
            "Configuration overridden from AWS SSM",
            extra={"keys": list(secret_overrides.keys())},
        )

    env_values = _gather_environment_values(settings_cls)
    if env_values:
        env_overrides = _build_overrides(settings_cls, env_values)
        data.update(env_overrides)
        log.info(
            "Configuration overridden from environment",
            extra={"keys": list(env_overrides.keys())},
        )

    return settings_cls(**data)


class SettingsManager(Generic[T]):
    """Cache manager for Pydantic settings loaded from YAML/ENV/SSM."""

    def __init__(
        self,
        settings_cls: Type[T],
        *,
        default_config_path: str = "config.yml",
    ) -> None:
        self._settings_cls = settings_cls
        self._default_config_path = default_config_path
        self._lock = threading.Lock()
        self._settings: T | None = None

    def _resolve(self, config_path: str | None) -> str:
        # Explicit path > CONFIG_FILE env var > default. Without the env lookup here,
        # callers that don't pass a path (e.g. Alembic env.py) silently ignore CONFIG_FILE.
        return config_path or os.getenv("CONFIG_FILE") or self._default_config_path

    def set(self, config_path: str | None = None) -> T:
        with self._lock:
            self._settings = load_settings(self._settings_cls, self._resolve(config_path))
            return self._settings

    def get(self) -> T:
        with self._lock:
            if self._settings is None:
                self._settings = load_settings(self._settings_cls, self._resolve(None))
            return self._settings
