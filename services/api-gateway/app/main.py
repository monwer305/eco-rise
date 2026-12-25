from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from eco_common.body_limit import BodyLimitMiddleware
from eco_common.errors import install_error_handlers
from eco_common.observability import init_error_tracking, install_metrics
from app.api.routes import activities, admin, auth, circles, community, gateway, health, leaderboard
from app.api.schemas import install_openapi
from app.api.session_cookie import SESSION_MODE_HEADER
from app.config_utils import ConfigMapper
from app.logging_config import get_gateway_logger, setup_logging
from app.request_context import REQUEST_ID_HEADER, RequestContextMiddleware
from app.services.registry import close_clients

API_PREFIX = "/v1"


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    yield
    await close_clients()


def create_app() -> FastAPI:
    ConfigMapper.set()
    setup_logging()
    settings = ConfigMapper.get()
    logger = get_gateway_logger(__name__)

    init_error_tracking("api-gateway", ConfigMapper.get())  # Sentry, only if SENTRY_DSN is set
    app = FastAPI(title=settings.APP_NAME, debug=settings.DEBUG, lifespan=lifespan)
    install_error_handlers(app)  # one error format for every service (eco_common.errors)
    app.add_middleware(  # added first: innermost, so the 413 is counted and has the id and CORS headers
        BodyLimitMiddleware,
        max_bytes=settings.MAX_BODY_BYTES,
        # Refuses larger pictures itself (put_my_avatar); this is only a backstop above its limit.
        route_limits={
            ("PUT", f"{API_PREFIX}/users/me/avatar"): settings.AVATAR_UPLOAD_MAX_BYTES + settings.MAX_BODY_BYTES
        },
    )
    install_metrics(app, "api-gateway", ConfigMapper.get())  # Prometheus, on METRICS_PORT

    app.add_middleware(RequestContextMiddleware)
    if settings.CORS_ALLOW_ORIGINS:
        # Entries are exact origins (validated in Settings: never "*"), since credentials (the
        # web session cookie) with any origin would let every site use them.
        # Added last so it runs first: preflight requests are answered before anything else.
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.CORS_ALLOW_ORIGINS,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            # Idempotency-Key: apps retry logs safely (docs/conventions.md#retries-from-clients);
            # X-Session-Mode: web sessions in an httpOnly cookie (ADR 0008).
            allow_headers=[
                "Authorization", "Content-Type", "Idempotency-Key", REQUEST_ID_HEADER, SESSION_MODE_HEADER,
            ],
            expose_headers=[REQUEST_ID_HEADER, "Retry-After", "Idempotent-Replayed", "Content-Disposition"],
            allow_credentials=True,  # the refresh cookie (web); only with the explicit list above
        )

    # Health stays unversioned (probes, load balancers); the public API is versioned, so a
    # breaking change can ship as /v2 while apps still on /v1 keep working.
    app.include_router(health.router)
    for module in (auth, activities, leaderboard, community, circles, gateway, admin):
        app.include_router(module.router, prefix=API_PREFIX)

    install_openapi(app)  # docs-only request/response schemas (app/api/schemas)

    logger.info("API Gateway initialised", extra={"cors_origins": settings.CORS_ALLOW_ORIGINS})
    return app


app = create_app()
