from fastapi import FastAPI, status
from fastapi.middleware.cors import CORSMiddleware

from app.auth import routes as auth_routes
from app.config_utils import ConfigMapper
from app.db import dispose_all_pools
from app.logging_config import get_logger
from app.users import routes as user_routes
from app.utils.jwt import build_jwks

# Ensure configuration is loaded before the application starts serving requests.
ConfigMapper.set()

app = FastAPI(title="Auth Service", version="1.0.0")
log = get_logger(__name__)

# Basic CORS scaffolding for trusted frontends; adjust origins per environment.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost", "http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(auth_routes.router)
app.include_router(user_routes.router)
app.include_router(user_routes.admin_router)

log.info("FastAPI application configured")


@app.on_event("shutdown")
def shutdown_event() -> None:
    """Dispose database pools during application shutdown."""

    dispose_all_pools()
    log.info("Shutdown complete: database pools disposed")


@app.get("/status", status_code=status.HTTP_200_OK)
def health():
    """Report basic service health for liveness checks.

    Returns:
        dict[str, str]: Simple status payload.
    """
    return {"status": "ok"}


@app.get("/.well-known/jwks.json", include_in_schema=False)
def jwks():
    """Expose the JSON Web Key Set for verifying issued JWTs.

    Returns:
        dict[str, object]: JWKS document describing the active signing key.
    """
    return build_jwks()
