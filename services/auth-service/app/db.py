from __future__ import annotations

from contextlib import contextmanager
from typing import Generator

from fastapi import Depends
from sqlalchemy.orm import Session

from eco_common.db import (
    dispose_all_sync_pools,
    dispose_sync_pool,
    get_sync_session,
)

from app.config_utils import ConfigMapper, Settings, get_settings
from app.logging_config import get_logger

log = get_logger(__name__)


@contextmanager
def get_db(database_url: str):
    settings = ConfigMapper.get()
    with get_sync_session(
        database_url,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_timeout=settings.DB_POOL_TIMEOUT,
        pool_recycle=settings.DB_POOL_RECYCLE,
    ) as session:
        yield session


def dispose_pool(database_url: str) -> None:
    dispose_sync_pool(database_url)


def dispose_all_pools() -> None:
    dispose_all_sync_pools()


def get_db_session(
    settings: Settings = Depends(get_settings),
) -> Generator[Session, None, None]:
    with get_sync_session(
        settings.database_uri,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_timeout=settings.DB_POOL_TIMEOUT,
        pool_recycle=settings.DB_POOL_RECYCLE,
    ) as session:
        yield session
