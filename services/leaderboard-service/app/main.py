from __future__ import annotations

from fastapi import FastAPI

from app.api import router
from app.config_utils import ConfigMapper
from app.db import dispose_engine
from app.logging_config import get_logger, setup_logging
from app.workers.rabbitmq import start_consumer, stop_consumer


def create_app() -> FastAPI:
    ConfigMapper.set()
    setup_logging()
    settings = ConfigMapper.get()
    logger = get_logger(__name__)

    application = FastAPI(title="Leaderboard Service", version="0.1.0", debug=settings.DEBUG)
    application.include_router(router)

    @application.on_event("startup")
    async def on_startup() -> None:
        await start_consumer()

    @application.on_event("shutdown")
    async def on_shutdown() -> None:
        await dispose_engine()
        await stop_consumer()
        logger.info("Shutdown complete: database engine disposed")

    logger.info("Leaderboard service configured")
    return application


app = create_app()
