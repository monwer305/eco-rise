from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from eco_common.body_limit import BodyLimitMiddleware
from eco_common.errors import install_error_handlers
from eco_common.observability import init_error_tracking, install_metrics
from eco_common.request_id import RequestIdMiddleware
from app.api import router
from app.circles.challenge_routes import router as challenges_router
from app.circles.routes import router as circles_router
from app.circles.metrics import serve_open_reports, stop_serving
from app.circles.moderation_routes import router as moderation_router
from app.circles.report_routes import admin_router as circles_admin_router, router as reports_router
from app.config_utils import ConfigMapper
from app.db import dispose_engine
from app.logging_config import get_logger, setup_logging
from app.workers.rabbitmq import start_consumer, stop_consumer


def create_app() -> FastAPI:
    ConfigMapper.set()
    setup_logging()
    settings = ConfigMapper.get()
    logger = get_logger(__name__)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await start_consumer()
        serve_open_reports(asyncio.get_running_loop())  # whatever CIRCLES_ENABLED says
        yield
        stop_serving()
        await stop_consumer()  # stop consuming before the database goes away
        await dispose_engine()
        logger.info("Shutdown complete: database engine disposed")

    init_error_tracking("community-service", ConfigMapper.get())  # Sentry, only if SENTRY_DSN is set
    app = FastAPI(title="Community Service", version="0.1.0", debug=settings.DEBUG, lifespan=lifespan)
    install_error_handlers(app)  # one error format for every service (eco_common.errors)
    app.add_middleware(BodyLimitMiddleware, max_bytes=settings.MAX_BODY_BYTES)  # added first: innermost
    install_metrics(app, "community-service", ConfigMapper.get())  # Prometheus, on METRICS_PORT
    app.add_middleware(RequestIdMiddleware)  # added last: outermost, so every log has the id
    app.include_router(router)
    app.include_router(circles_admin_router)  # always: reports made before a switch-off still need handling
    if settings.CIRCLES_ENABLED:  # off: unknown to the router, and so absent from /openapi.json too
        app.include_router(circles_router, prefix="/circles")
        app.include_router(moderation_router)  # /circles/{id}/..., /blocks
        app.include_router(reports_router)
        app.include_router(challenges_router)

    logger.info("Community service configured")
    return app


app = create_app()
