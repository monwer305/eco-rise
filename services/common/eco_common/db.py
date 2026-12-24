"""Reusable database pooling helpers for EcoRise services."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager, contextmanager
from typing import Dict

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import QueuePool
from starlette.exceptions import HTTPException

from .logging import get_logger

log = get_logger(__name__)


def safe_url(database_url: str) -> str:
    """The URL for logs: password masked (``***``), or a placeholder if it can't be parsed."""
    try:
        return make_url(database_url).render_as_string(hide_password=True)
    except Exception:  # pylint: disable=broad-except  # never let logging leak or fail
        return "<unparseable database url>"


# --- synchronous -----------------------------------------------------------------

_sync_pools: Dict[str, "_SyncPool"] = {}
_sync_lock = threading.Lock()


class _SyncPool:
    def __init__(
        self,
        database_url: str,
        *,
        pool_size: int,
        max_overflow: int,
        pool_timeout: int,
        pool_recycle: int,
    ) -> None:
        self.engine: Engine = create_engine(
            database_url,
            poolclass=QueuePool,
            pool_size=pool_size,
            max_overflow=max_overflow,
            pool_timeout=pool_timeout,
            pool_recycle=pool_recycle,
            pool_pre_ping=True,
            # Errors and tracebacks would quote the statement's values (emails, hashes).
            hide_parameters=True,
            future=True,
        )
        self.session_factory: sessionmaker[Session] = sessionmaker(
            bind=self.engine,
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )
        # Backwards-compatible alias expected by existing tests and services.
        self.SessionLocal = self.session_factory
        log.info(
            "Sync database pool initialised",
            extra={
                "database_url": safe_url(database_url),
                "pool_size": pool_size,
                "max_overflow": max_overflow,
                "pool_timeout": pool_timeout,
                "pool_recycle": pool_recycle,
            },
        )


@contextmanager
def get_sync_session(
    database_url: str,
    *,
    pool_size: int,
    max_overflow: int,
    pool_timeout: int,
    pool_recycle: int,
) -> Generator[Session, None, None]:
    if database_url not in _sync_pools:
        with _sync_lock:
            if database_url not in _sync_pools:
                _sync_pools[database_url] = _SyncPool(
                    database_url,
                    pool_size=pool_size,
                    max_overflow=max_overflow,
                    pool_timeout=pool_timeout,
                    pool_recycle=pool_recycle,
                )
    pool = _sync_pools[database_url]
    session = pool.session_factory()
    log.debug("Sync session opened", extra={"database_url": safe_url(database_url)})
    try:
        yield session
        session.commit()
        log.debug("Sync session committed", extra={"database_url": safe_url(database_url)})
    except HTTPException:
        # An ordinary API answer (401, 404, ...) raised inside the session: not an error.
        session.rollback()
        log.debug("Sync session rolled back (HTTP error)", extra={"database_url": safe_url(database_url)})
        raise
    except Exception:
        session.rollback()
        log.exception("Sync session rolled back", extra={"database_url": safe_url(database_url)})
        raise
    finally:
        session.close()
        log.debug("Sync session closed", extra={"database_url": safe_url(database_url)})


def dispose_sync_pool(database_url: str) -> None:
    pool = _sync_pools.pop(database_url, None)
    if pool:
        pool.engine.dispose()
        log.info("Sync database pool disposed", extra={"database_url": safe_url(database_url)})


def dispose_all_sync_pools() -> None:
    for url in list(_sync_pools.keys()):
        dispose_sync_pool(url)


# --- asynchronous -----------------------------------------------------------------

_async_pools: Dict[str, "_AsyncPool"] = {}
_async_lock = asyncio.Lock()


class _AsyncPool:
    def __init__(
        self,
        database_url: str,
        *,
        pool_size: int,
        max_overflow: int,
        pool_timeout: int,
        pool_recycle: int,
        echo: bool,
    ) -> None:
        self.engine: AsyncEngine = create_async_engine(
            database_url,
            pool_size=pool_size,
            max_overflow=max_overflow,
            pool_timeout=pool_timeout,
            pool_recycle=pool_recycle,
            pool_pre_ping=True,
            echo=echo,
            hide_parameters=True,  # as for the sync pool: no values in errors or logs
            future=True,
        )
        self.session_factory = async_sessionmaker(
            bind=self.engine,
            expire_on_commit=False,
            autoflush=False,
            autocommit=False,
        )
        log.info(
            "Async database pool initialised",
            extra={
                "database_url": safe_url(database_url),
                "pool_size": pool_size,
                "max_overflow": max_overflow,
                "pool_timeout": pool_timeout,
                "pool_recycle": pool_recycle,
            },
        )


async def _ensure_async_pool(
    database_url: str,
    *,
    pool_size: int,
    max_overflow: int,
    pool_timeout: int,
    pool_recycle: int,
    echo: bool,
) -> None:
    if database_url in _async_pools:
        return
    async with _async_lock:
        if database_url not in _async_pools:
            _async_pools[database_url] = _AsyncPool(
                database_url,
                pool_size=pool_size,
                max_overflow=max_overflow,
                pool_timeout=pool_timeout,
                pool_recycle=pool_recycle,
                echo=echo,
            )


@asynccontextmanager
async def get_async_session(
    database_url: str,
    *,
    pool_size: int,
    max_overflow: int,
    pool_timeout: int,
    pool_recycle: int,
    echo: bool,
) -> AsyncGenerator[AsyncSession, None]:
    await _ensure_async_pool(
        database_url,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_timeout=pool_timeout,
        pool_recycle=pool_recycle,
        echo=echo,
    )
    pool = _async_pools[database_url]
    session: AsyncSession | None = None
    try:
        session = pool.session_factory()
        log.debug("Async session opened", extra={"database_url": safe_url(database_url)})
        yield session
        await session.commit()
        log.debug("Async session committed", extra={"database_url": safe_url(database_url)})
    except HTTPException:
        if session is not None:
            await session.rollback()
        log.debug("Async session rolled back (HTTP error)", extra={"database_url": safe_url(database_url)})
        raise
    except Exception:
        if session is not None:
            await session.rollback()
        log.exception("Async session rolled back", extra={"database_url": safe_url(database_url)})
        raise
    finally:
        if session is not None:
            await session.close()
            log.debug("Async session closed", extra={"database_url": safe_url(database_url)})


async def dispose_async_pool(database_url: str) -> None:
    pool = _async_pools.pop(database_url, None)
    if pool:
        await pool.engine.dispose()
        log.info("Async database pool disposed", extra={"database_url": safe_url(database_url)})


async def dispose_all_async_pools() -> None:
    for url in list(_async_pools.keys()):
        await dispose_async_pool(url)
