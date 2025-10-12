"""Database session utilities for the activity service."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.db import (
    dispose_all_async_pools,
    dispose_async_pool,
    get_async_session,
)

from app.config_utils import ConfigMapper


@asynccontextmanager
async def get_db(database_url: str) -> AsyncGenerator[AsyncSession, None]:
    settings = ConfigMapper.get()
    async with get_async_session(
        database_url,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_timeout=settings.DB_POOL_TIMEOUT,
        pool_recycle=settings.DB_POOL_RECYCLE,
        echo=settings.DEBUG,
    ) as session:
        yield session


async def dispose_pool(database_url: str) -> None:
    await dispose_async_pool(database_url)


async def dispose_all_pools() -> None:
    await dispose_all_async_pools()
