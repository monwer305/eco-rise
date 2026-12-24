"""Health endpoints: `/health` (liveness), `/health/ready` (readiness) and the deprecated `/status`."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from eco_common.db import get_sync_session

from app.config_utils import ConfigMapper
from app.logging_config import get_logger

log = get_logger(__name__)

router = APIRouter(tags=["health"])


@router.get("/health", summary="Liveness: the process is up")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/status", deprecated=True, summary="Deprecated alias of /health")
async def status_() -> dict[str, str]:
    return {"status": "ok"}


def _database_answers(timeout_seconds: float) -> None:
    settings = ConfigMapper.get()
    with get_sync_session(
        settings.database_uri,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_timeout=settings.DB_POOL_TIMEOUT,
        pool_recycle=settings.DB_POOL_RECYCLE,
    ) as session:
        # The probe must not hold a connection for long when the database is slow.
        session.execute(text("SELECT set_config('statement_timeout', :ms, true)"), {"ms": f"{int(timeout_seconds * 1000)}ms"})
        session.execute(text("SELECT 1"))


async def database_ready() -> bool:
    timeout = ConfigMapper.get().HEALTH_DB_TIMEOUT_SECONDS
    try:
        await asyncio.wait_for(run_in_threadpool(_database_answers, timeout), timeout=timeout)
    except (SQLAlchemyError, TimeoutError) as exc:
        # The exception type only: driver messages can carry the host and user.
        log.warning("Readiness: database check failed", extra={"error": type(exc).__name__})
        return False
    return True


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
