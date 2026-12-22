from __future__ import annotations

import logging

from eco_common.logging import get_logger, setup_logging as eco_setup_logging

# The gateway logs one line per request itself (app.access: method, path, status, duration,
# request id). These would duplicate it: httpx logs every downstream call with its internal
# URL, uvicorn.access every request including the health checks run every few seconds.
_QUIET_LOGGERS = ("httpx", "httpcore", "uvicorn.access")


def setup_logging() -> None:
    eco_setup_logging()
    for name in _QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


def get_gateway_logger(name: str) -> logging.Logger:
    return get_logger(name)
