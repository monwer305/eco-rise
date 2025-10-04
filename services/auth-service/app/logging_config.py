"""Central logging configuration utilities for the auth service."""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
from typing import Any, Dict

_LOG_SETUP_LOCK = threading.Lock()
_LOGGING_CONFIGURED = False


class ConsoleFormatter(logging.Formatter):
    """Format log records for human-friendly console output."""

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
        if not extras:
            return base

        extras_str = " ".join(f"{key}={value}" for key, value in extras.items())
        return f"{base} | {extras_str}"


class JsonFormatter(logging.Formatter):
    """Format log records as JSON for structured logging."""

    default_time_format = "%Y-%m-%dT%H:%M:%S"
    default_msec_format = "%s.%03dZ"

    def format(self, record: logging.LogRecord) -> str:
        record_dict: Dict[str, Any] = {
            "timestamp": self.formatTime(record, self.default_time_format),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        if record.exc_info:
            record_dict["exc_info"] = self.formatException(record.exc_info)
        if record.stack_info:
            record_dict["stack_info"] = self.formatStack(record.stack_info)

        for key, value in record.__dict__.items():
            if key not in record_dict and key not in ConsoleFormatter._reserved_keys:
                record_dict[key] = value

        return json.dumps(record_dict, ensure_ascii=False)


def setup_logging() -> None:
    """Configure the root logger for structured JSON output."""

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

        # Ensure third-party loggers propagate to the root logger.
        for logger_name in ("uvicorn", "uvicorn.access", "uvicorn.error", "fastapi"):
            third_party_logger = logging.getLogger(logger_name)
            third_party_logger.handlers.clear()
            third_party_logger.propagate = True

        _LOGGING_CONFIGURED = True


def get_logger(name: str | None = None) -> logging.Logger:
    """Return a module-specific logger configured for JSON output.

    Args:
        name (str | None): Name of the logger. Defaults to ``__name__`` when
            omitted, mirroring ``logging.getLogger``.

    Returns:
        logging.Logger: Configured logger instance.
    """

    setup_logging()
    return logging.getLogger(name)
