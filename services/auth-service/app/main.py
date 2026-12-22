from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware

from eco_common.errors import install_error_handlers
from app.auth import routes as auth_routes
from app.config_utils import ConfigMapper
from app.db import dispose_all_pools
from app.logging_config import get_logger, setup_logging
from app.users import routes as user_routes
from app.utils.jwt import build_jwks


def create_app() -> FastAPI:
    ConfigMapper.set()
    setup_logging()
    ConfigMapper.get()
    logger = get_logger(__name__)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        dispose_all_pools()
        logger.info("Shutdown complete: database pools disposed")

    app = FastAPI(title="Auth Service", version="1.0.0", lifespan=lifespan)
    install_error_handlers(app)  # one error format for every service (eco_common.errors)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost", "http://localhost:3000"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(auth_routes.router)
    app.include_router(user_routes.router)
    app.include_router(user_routes.admin_router)

    logger.info("FastAPI application configured")

    @app.get("/status", status_code=status.HTTP_200_OK)
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/.well-known/jwks.json", include_in_schema=False)
    def jwks() -> dict[str, object]:
        return build_jwks()

    return app


app = create_app()
