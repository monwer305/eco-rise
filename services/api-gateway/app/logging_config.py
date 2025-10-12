from __future__ import annotations

import logging

from eco_common.logging import get_logger, setup_logging as eco_setup_logging


def setup_logging() -> None:
    eco_setup_logging()


def get_gateway_logger(name: str) -> logging.Logger:
    return get_logger(name)
