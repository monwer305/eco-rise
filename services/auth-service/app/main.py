from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from eco_common.body_limit import BodyLimitMiddleware
from eco_common.errors import install_error_handlers
from eco_common.observability import init_error_tracking, install_metrics
from eco_common.request_id import RequestIdMiddleware
from app.auth import routes as auth_routes
from app.config_utils import ConfigMapper
from app.db import dispose_all_pools
from app import health
from app.internal import routes as internal_routes
from app.logging_config import get_logger, setup_logging
from app.services import avatars
from app.services.account_deletion import start_deletion_worker, stop_deletion_worker
from app.users import routes as user_routes
from app.utils.jwt import build_jwks


def create_app() -> FastAPI:
    ConfigMapper.set()
    setup_logging()
    settings = ConfigMapper.get()
    logger = get_logger(__name__)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        start_deletion_worker()  # account deletion outbox (ADR 0007)
        yield
        await stop_deletion_worker()
        avatars.shutdown_executor()  # the picture decoding threads (ADR 0009)
        dispose_all_pools()
        logger.info("Shutdown complete: database pools disposed")

    if not settings.REDIS_URL:
        logger.warning("REDIS_URL is not set; rate limits count per process and reset on restart")

    init_error_tracking("auth-service", ConfigMapper.get())  # Sentry, only if SENTRY_DSN is set
    app = FastAPI(title="Auth Service", version="1.0.0", lifespan=lifespan)
    install_error_handlers(app)  # one error format for every service (eco_common.errors)
    app.add_middleware(  # added first: innermost, so the 413 is counted and has the id and CORS headers
        BodyLimitMiddleware,
        max_bytes=settings.MAX_BODY_BYTES,
        # Refuses larger pictures itself (_read_upload); this is only a backstop above its limit.
        route_limits={
            ("PUT", "/users/me/avatar"): settings.AVATAR_MAX_BYTES
            + user_routes.MULTIPART_OVERHEAD_BYTES
            + settings.MAX_BODY_BYTES
        },
    )
    install_metrics(app, "auth-service", ConfigMapper.get())  # Prometheus, on METRICS_PORT

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost", "http://localhost:3000"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(RequestIdMiddleware)  # added last: outermost, so every log has the id

    app.include_router(auth_routes.router)
    app.include_router(user_routes.router)
    app.include_router(user_routes.admin_router)
    app.include_router(internal_routes.router)
    app.include_router(health.router)  # /health, /health/ready and the deprecated /status

    logger.info("FastAPI application configured")

    @app.get("/.well-known/jwks.json", include_in_schema=False)
    def jwks() -> dict[str, object]:
        return build_jwks()

    return app


app = create_app()
