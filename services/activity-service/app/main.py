"""FastAPI application entry point for Activity Service."""

from __future__ import annotations

from fastapi import FastAPI

from app.api.routes import activities, admin, submissions
from app.config_utils import ConfigMapper
from app.db import dispose_all_pools
from app.logging_config import get_logger, setup_logging
from app.utils.rate_limit import configure_submission_rate_limiter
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

    application = FastAPI(title=settings.APP_NAME)

    prefix = settings.API_V1_PREFIX.rstrip("/")
    application.include_router(submissions.router, prefix=prefix)
    application.include_router(admin.router, prefix=prefix)
    application.include_router(activities.router, prefix=prefix)

    @application.get("/health", tags=["health"])
    async def healthcheck() -> dict[str, str]:
        return {"status": "ok"}

    @application.on_event("shutdown")
    async def on_shutdown() -> None:
        await close_message_bus()
        await dispose_all_pools()
        logger.info("Shutdown complete: database pools disposed")

    logger.info("Activity service application configured", extra={"prefix": prefix})
    return application


app = create_app()
