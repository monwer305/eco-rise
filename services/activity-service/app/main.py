"""FastAPI application entry point for Activity Service."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from eco_common.body_limit import BodyLimitMiddleware
from eco_common.errors import install_error_handlers
from eco_common.observability import init_error_tracking, install_metrics
from eco_common.request_id import RequestIdMiddleware
from app.api.routes import activities, admin, favourites, internal, milestones, submissions
from app.config_utils import ConfigMapper
from app.db import dispose_all_pools
from app.logging_config import get_logger, setup_logging
from app.utils.rate_limit import configure_submission_rate_limiter
from app.services.award_outbox import start_outbox_worker, stop_outbox_worker
from app.services.message_bus import close_connection as close_message_bus

def create_app() -> FastAPI:
    ConfigMapper.set()
    setup_logging()
    settings = ConfigMapper.get()
    logger = get_logger(__name__)
    configure_submission_rate_limiter(
        settings.RATE_LIMIT_SUBMISSION_PER_MINUTE,
        settings.RATE_LIMIT_SUBMISSION_WINDOW_SECONDS,
        settings.RATE_LIMIT_REDIS_URL,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        start_outbox_worker()
        yield
        await stop_outbox_worker()
        await close_message_bus()
        await dispose_all_pools()
        logger.info("Shutdown complete: database pools disposed")

    init_error_tracking("activity-service", ConfigMapper.get())  # Sentry, only if SENTRY_DSN is set
    app = FastAPI(title=settings.APP_NAME, lifespan=lifespan)
    install_error_handlers(app)  # one error format for every service (eco_common.errors)
    app.add_middleware(BodyLimitMiddleware, max_bytes=settings.MAX_BODY_BYTES)  # added first: innermost
    install_metrics(app, "activity-service", ConfigMapper.get())  # Prometheus, on METRICS_PORT
    app.add_middleware(RequestIdMiddleware)  # added last: outermost

    prefix = settings.API_V1_PREFIX.rstrip("/")
    app.include_router(submissions.router, prefix=prefix)
    app.include_router(favourites.router, prefix=prefix)
    app.include_router(milestones.router, prefix=prefix)
    app.include_router(admin.router, prefix=prefix)
    app.include_router(activities.router, prefix=prefix)
    app.include_router(internal.router)  # /internal/..., service-to-service only

    @app.get("/health", tags=["health"])
    async def healthcheck() -> dict[str, str]:
        return {"status": "ok"}

    logger.info("Activity service application configured", extra={"prefix": prefix})
    return app


app = create_app()
