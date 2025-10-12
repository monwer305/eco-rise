from __future__ import annotations

from fastapi import FastAPI

from app.api.routes import activities, auth, gateway
from app.config_utils import ConfigMapper
from app.logging_config import setup_logging, get_gateway_logger


def create_app() -> FastAPI:
    ConfigMapper.set()
    setup_logging()
    settings = ConfigMapper.get()
    logger = get_gateway_logger(__name__)

    application = FastAPI(title=settings.APP_NAME, debug=settings.DEBUG)

    application.include_router(auth.router)
    application.include_router(activities.router)
    application.include_router(gateway.router)

    @application.get("/health", tags=["health"])
    async def healthcheck() -> dict[str, str]:
        return {"status": "ok"}

    logger.info("API Gateway initialised")
    return application


app = create_app()
