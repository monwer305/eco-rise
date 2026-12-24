"""Health endpoints: `/health` (liveness), `/health/ready` (readiness) and the deprecated `/status`.

The readiness probe runs one database check at a time, on its own thread, over its own
connection with connect and statement timeouts, and caches the result for a second: a timed-out
`wait_for` leaves its thread running, and probes every 5 s on a dead database must not starve
the request threadpool. It doesn't use the request pool (no pool wait, no logged traceback).
"""

from __future__ import annotations

import asyncio
import math
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.pool import NullPool

from app.config_utils import ConfigMapper
from app.logging_config import get_logger

log = get_logger(__name__)

router = APIRouter(tags=["health"])

CACHE_SECONDS = 1.0

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="auth-health")
_state_lock = threading.Lock()
_inflight: Future[bool] | None = None
_cached: tuple[float, bool] | None = None  # (monotonic time, result)
_last_ok: bool | None = None
_engines: dict[str, Engine] = {}


@router.get("/health", summary="Liveness: the process is up")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/status", deprecated=True, summary="Deprecated alias of /health")
async def status_() -> dict[str, str]:
    return {"status": "ok"}


def _database_url() -> str:
    return ConfigMapper.get().database_uri


def _engine(url: str, timeout_seconds: float) -> Engine:
    engine = _engines.get(url)
    if engine is None:
        engine = create_engine(
            url,
            poolclass=NullPool,  # one short connection per check (at most one a second)
            connect_args={
                "connect_timeout": max(1, math.ceil(timeout_seconds)),
                "options": f"-c statement_timeout={int(timeout_seconds * 1000)}",
            },
        )
        _engines[url] = engine
    return engine


def _probe(timeout_seconds: float) -> bool:
    global _last_ok  # noqa: PLW0603
    try:
        with _engine(_database_url(), timeout_seconds).connect() as conn:
            conn.execute(text("SELECT 1"))
        ok = True
    except SQLAlchemyError as exc:
        ok = False
        if _last_ok is not False:  # once per outage; the type only (driver text names host and user)
            log.warning("Readiness: database check failed", extra={"error": type(exc).__name__})
    if ok and _last_ok is False:
        log.info("Readiness: database answers again")
    _last_ok = ok
    return ok


def _current_probe(timeout_seconds: float) -> Future[bool] | bool:
    """The cached result, or the check in flight (started if none is)."""
    global _inflight  # noqa: PLW0603
    with _state_lock:
        if _cached is not None and time.monotonic() - _cached[0] < CACHE_SECONDS:
            return _cached[1]
        if _inflight is None or _inflight.done():
            _inflight = _executor.submit(_probe, timeout_seconds)
        return _inflight


async def database_ready() -> bool:
    global _cached  # noqa: PLW0603
    timeout = ConfigMapper.get().HEALTH_DB_TIMEOUT_SECONDS
    probe = _current_probe(timeout)
    if isinstance(probe, bool):
        return probe
    try:
        ok = await asyncio.wait_for(asyncio.wrap_future(probe), timeout=timeout)
    except TimeoutError:
        ok = False  # the check keeps its one thread; later calls wait on it, none start
    with _state_lock:
        _cached = (time.monotonic(), ok)
    return ok


@router.get(
    "/health/ready",
    response_model=None,
    summary="Readiness: the process is up and its database answers",
    responses={503: {"description": "The database doesn't answer (`degraded`)"}},
)
async def ready() -> JSONResponse:
    database_ok = await database_ready()
    return JSONResponse(
        status_code=200 if database_ok else 503,
        content={"status": "ok" if database_ok else "degraded", "checks": {"database": "ok" if database_ok else "unavailable"}},
    )

