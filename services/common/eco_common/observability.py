"""Metrics and error tracking, the same way in every service.

    class Settings(ObservabilitySettings): ...        # METRICS_PORT, SENTRY_* settings

    def create_app():
        settings = ConfigMapper.get()
        init_error_tracking("activity-service", settings)  # before the app is built
        app = FastAPI(...)
        install_metrics(app, "activity-service", settings)

Metrics are Prometheus metrics served on their own port (METRICS_PORT, e.g. 9000), never on
the API port: the ingress only routes the API port, so metrics can't leak to the internet.
Unset METRICS_PORT and nothing is served (tests, local runs); the counters still work.

Error tracking is Sentry, and is off unless SENTRY_DSN is set. No personal data is sent
(send_default_pii=False): no IPs, cookies, headers or request bodies.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from fastapi import FastAPI
from prometheus_client import Counter, Histogram, start_http_server
from pydantic import BaseModel
from starlette.types import ASGIApp, Message, Receive, Scope, Send

log = logging.getLogger(__name__)


class ObservabilitySettings(BaseModel):
    """Settings every service shares; service Settings models inherit from this."""

    METRICS_PORT: int | None = None
    SENTRY_DSN: str | None = None
    SENTRY_TRACES_SAMPLE_RATE: float = 0.0


HTTP_REQUESTS = Counter(
    "ecorise_http_requests_total",
    "HTTP requests handled, by route template and status.",
    ["service", "method", "route", "status"],
)
HTTP_LATENCY = Histogram(
    "ecorise_http_request_duration_seconds",
    "Time to handle an HTTP request.",
    ["service", "method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)

_server_lock = threading.Lock()
_server_port: int | None = None


class MetricsMiddleware:
    """Counts requests and their duration, labelled by route *template* (/v1/activities/{id}),
    never the raw path, so ids don't create a new time series each."""

    def __init__(self, app: ASGIApp, service: str) -> None:
        self.app = app
        self.service = service

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        status = 500
        start = time.perf_counter()

        async def send_wrapper(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            route = scope.get("route")
            template = getattr(route, "path", None) or "unmatched"
            method = scope.get("method", "")
            HTTP_REQUESTS.labels(self.service, method, template, str(status)).inc()
            HTTP_LATENCY.labels(self.service, method, template).observe(time.perf_counter() - start)


def start_metrics_server(port: int) -> None:
    """Serve /metrics on `port` (once per process; later calls are no-ops)."""
    global _server_port
    with _server_lock:
        if _server_port is not None:
            return
        start_http_server(port)
        _server_port = port
        log.info("Metrics served", extra={"port": port})


def install_metrics(app: FastAPI, service: str, settings: Any) -> None:
    app.add_middleware(MetricsMiddleware, service=service)
    port = getattr(settings, "METRICS_PORT", None)
    if port:
        start_metrics_server(int(port))


def _scrub(event: dict[str, Any], _hint: dict[str, Any]) -> dict[str, Any]:
    # Defence in depth on top of send_default_pii=False: never ship headers or bodies.
    request = event.get("request")
    if isinstance(request, dict):
        for key in ("headers", "cookies", "data", "query_string", "env"):
            request.pop(key, None)
    # Outgoing calls: their query strings hold user ids (/internal/users/profiles?ids=...).
    crumbs = event.get("breadcrumbs")
    if isinstance(crumbs, dict):
        # httpx also logs each call with its full URL; the SDK's own breadcrumb for it is enough.
        crumbs["values"] = [c for c in crumbs.get("values") or [] if c.get("category") != "httpx"]
    for call in [*(crumbs["values"] if isinstance(crumbs, dict) else []), *(event.get("spans") or [])]:
        (call.get("data") or {}).pop("http.query", None)
    return event


def init_error_tracking(service: str, settings: Any) -> bool:
    """Start Sentry if SENTRY_DSN is set. Returns whether it was started."""
    dsn = getattr(settings, "SENTRY_DSN", None)
    if not dsn:
        return False
    import sentry_sdk  # pylint: disable=import-outside-toplevel

    sentry_sdk.init(
        dsn=dsn,
        environment=getattr(settings, "ENVIRONMENT", None) or "local",
        server_name=service,
        send_default_pii=False,
        # Frames hold secrets and personal data (headers, settings, DATABASE_URL, payloads), and a
        # handled 5xx is captured too, not only a crash.
        include_local_variables=False,
        traces_sample_rate=float(getattr(settings, "SENTRY_TRACES_SAMPLE_RATE", 0.0) or 0.0),
        before_send=_scrub,
        before_send_transaction=_scrub,  # traces never go through before_send
    )
    sentry_sdk.set_tag("service", service)
    log.info("Error tracking enabled", extra={"service": service})
    return True
