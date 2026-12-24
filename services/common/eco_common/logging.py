"""Shared logging configuration utilities for EcoRise services."""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
from typing import Any, Dict

from eco_common.request_id import current_request_id

_LOG_SETUP_LOCK = threading.Lock()
_LOGGING_CONFIGURED = False

_SENSITIVE_KEYWORDS = (
    "password",
    "secret",
    "token",
    "authorization",
    "api_key",
    "email",
    "credential",
    "refresh",
    "access",
)
_REDACTED = "[redacted]"


def _sanitize_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _sanitize_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return type(value)(_sanitize_value(item) for item in value)
    if isinstance(value, bytes):
        return _REDACTED
    if isinstance(value, str):
        return _REDACTED
    return value


def _sanitize_extras(extras: Dict[str, Any]) -> Dict[str, Any]:
    sanitized: Dict[str, Any] = {}
    for key, value in extras.items():
        key_lower = key.lower()
        if any(keyword in key_lower for keyword in _SENSITIVE_KEYWORDS):
            sanitized[key] = _sanitize_value(value)
        else:
            sanitized[key] = value
    return sanitized


def _request_id_of(record: logging.LogRecord) -> str | None:
    """An explicit ``extra={"request_id": ...}`` wins, else the request being handled."""
    explicit = getattr(record, "request_id", None)
    return explicit if explicit is not None else current_request_id()


class ConsoleFormatter(logging.Formatter):
    default_fmt = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
    default_datefmt = "%Y-%m-%d %H:%M:%S"

    _reserved_keys = {
        "name",
        "msg",
        "args",
        "levelname",
        "levelno",
        "pathname",
        "filename",
        "module",
        "exc_info",
        "exc_text",
        "stack_info",
        "lineno",
        "funcName",
        "created",
        "msecs",
        "relativeCreated",
        "thread",
        "threadName",
        "processName",
        "process",
        "message",
    }

    def __init__(self) -> None:
        super().__init__(fmt=self.default_fmt, datefmt=self.default_datefmt)

    def format(self, record: logging.LogRecord) -> str:
        base = super().format(record)
        extras = {
            key: value
            for key, value in record.__dict__.items()
            if key not in self._reserved_keys
        }
        request_id = _request_id_of(record)
        if request_id is not None:
            extras["request_id"] = request_id
        if extras:
            extras = _sanitize_extras(extras)
        if not extras:
            return base

        extras_str = " ".join(f"{key}={value}" for key, value in extras.items())
        return f"{base} | {extras_str}"


class JsonFormatter(logging.Formatter):
    default_time_format = "%Y-%m-%dT%H:%M:%S"
    default_msec_format = "%s.%03dZ"

    def format(self, record: logging.LogRecord) -> str:
        record_dict: Dict[str, Any] = {
            "timestamp": self.formatTime(record, self.default_time_format),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": _request_id_of(record),  # null outside a request
        }

        if record.exc_info:
            record_dict["exc_info"] = self.formatException(record.exc_info)
        if record.stack_info:
            record_dict["stack_info"] = self.formatStack(record.stack_info)

        for key, value in record.__dict__.items():
            if key not in record_dict and key not in ConsoleFormatter._reserved_keys:
                record_dict[key] = value

        if len(record_dict) > 3:  # if extras were added, sanitize relevant fields
            record_dict = _sanitize_extras(record_dict)

        return json.dumps(record_dict, ensure_ascii=False)


def setup_logging() -> None:
    global _LOGGING_CONFIGURED
    if _LOGGING_CONFIGURED:
        return

    with _LOG_SETUP_LOCK:
        if _LOGGING_CONFIGURED:
            return

        level = os.getenv("LOG_LEVEL", "INFO").upper()
        root_logger = logging.getLogger()
        root_logger.handlers.clear()
        root_logger.setLevel(level)

        handler = logging.StreamHandler(sys.stdout)
        log_format = os.getenv("LOG_FORMAT", "console").lower()
        if log_format == "json":
            formatter: logging.Formatter = JsonFormatter()
        else:
            formatter = ConsoleFormatter()
        handler.setFormatter(formatter)
        root_logger.addHandler(handler)

        for logger_name in ("uvicorn", "uvicorn.access", "uvicorn.error", "fastapi"):
            third_party_logger = logging.getLogger(logger_name)
            third_party_logger.handlers.clear()
            third_party_logger.propagate = True

        _LOGGING_CONFIGURED = True


def get_logger(name: str | None = None) -> logging.Logger:
    setup_logging()
    return logging.getLogger(name)
