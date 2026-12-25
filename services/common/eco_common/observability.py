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

Error tracking is Sentry, and is off unless SENTRY_DSN is set. Events and traces carry no personal
data and no ids of people or objects. `_scrub` builds each one again from the few fields it knows to be
harmless, so whatever else the SDK collects, now or after an upgrade, is left out:

- kept: exception types and stack traces (code only, no variables), the log message's template, the
  route template and method, the `service` tag, timings, and method, host and status of outgoing calls;
- never sent: exception messages, log parameters and `extra`, raw paths, query strings, headers,
  cookies, bodies, IPs, SQL, the text of breadcrumbs.

If scrubbing fails, the SDK drops the event. Log messages must be literals (`log.info("...", extra=...)`,
never an f-string): the template is sent as it is, apart from what looks like an id.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Collection, Iterable
from typing import Any
from urllib.parse import urlsplit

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


_EVENT_KEYS = (
    "event_id type timestamp start_timestamp platform level logger release environment server_name sdk modules"
).split()
_TRACE_KEYS = "trace_id span_id parent_span_id op origin status".split()
_SPAN_KEYS = [*_TRACE_KEYS, "start_timestamp", "timestamp"]
_CRUMB_KEYS = "type category level timestamp".split()
_FRAME_KEYS = "filename abs_path function module lineno pre_context context_line post_context in_app".split()
_CALL_DATA_KEYS = "http.method method http.response.status_code status_code db.system".split()
# UUIDs, long hex, email addresses, numbers: our own templates hold none, a library's message might.
_ID_LIKE = re.compile(r"\S+@\S+|\b[0-9a-fA-F]{8}[0-9a-fA-F-]*|\d+")


def _pick(source: dict[str, Any], keys: Collection[str]) -> dict[str, Any]:
    return {key: source[key] for key in keys if source.get(key) is not None}


def _values(event: dict[str, Any], key: str) -> Iterable[dict[str, Any]]:
    """The items of an interface the SDK sends as {"values": [...]}."""
    return (event.get(key) or {}).get("values") or []


def _scrub_exception(exc: dict[str, Any]) -> dict[str, Any]:
    clean = _pick(exc, ("type", "module"))  # "value", the message, quotes ids, emails, URLs
    frames = (exc.get("stacktrace") or {}).get("frames") or []
    clean["stacktrace"] = {"frames": [_pick(frame, _FRAME_KEYS) for frame in frames]}
    # How the exceptions of a chain belong together.
    mechanism = _pick(
        exc.get("mechanism") or {}, ("type", "handled", "exception_id", "parent_id", "source", "is_exception_group")
    )
    return {**clean, "mechanism": mechanism} if mechanism else clean


def _scrub_call_data(data: dict[str, Any] | None) -> dict[str, Any]:
    """An outgoing call: method, host and status, never the path or the query (ids in both)."""
    data = data or {}
    clean = _pick(data, _CALL_DATA_KEYS)
    host = urlsplit(str(data.get("url") or "")).hostname
    return {**clean, "host": host} if host else clean


def _scrub_span(span: dict[str, Any]) -> dict[str, Any]:
    clean = {**_pick(span, _SPAN_KEYS), "data": _scrub_call_data(span.get("data"))}
    op = str(span.get("op") or "")
    if op == "http.client":
        data = clean["data"]
        clean["description"] = f"{data.get('http.method', '')} {data.get('host', '')}".strip()
    elif op.startswith("db"):
        verb = str(span.get("description") or "").split(" ", 1)[0]  # SELECT, GET: not the statement or key
        clean["description"] = verb if verb.isalpha() and len(verb) <= 10 else op
    return clean


def _scrub(event: dict[str, Any], _hint: dict[str, Any]) -> dict[str, Any]:
    """A new event with only the fields known to hold no personal data and no ids (module docstring).

    Raising is safe: the SDK then drops the event.
    """
    clean = _pick(event, _EVENT_KEYS)
    clean["tags"] = _pick(dict(event.get("tags") or {}), ("service",))
    contexts = event.get("contexts") or {}
    clean["contexts"] = {
        "trace": _pick(contexts.get("trace") or {}, _TRACE_KEYS),
        "runtime": _pick(contexts.get("runtime") or {}, ("name", "version")),
    }
    # The SDK names the event after the route template once a route matched, before that after the URL.
    matched = (event.get("transaction_info") or {}).get("source") == "route"
    route = event.get("transaction") if matched else "unmatched"
    if event.get("transaction"):
        clean["transaction"] = route
        clean["transaction_info"] = {"source": "route"}
    if event.get("request"):
        clean["request"] = {**_pick(event["request"], ("method",)), "url": route or "unmatched"}
    if event.get("exception"):
        clean["exception"] = {"values": [_scrub_exception(exc) for exc in _values(event, "exception")]}
    if event.get("logentry"):
        template = str(event["logentry"].get("message") or "")
        clean["logentry"] = {"message": _ID_LIKE.sub("*", template)}
    if event.get("breadcrumbs"):
        # httpx also logs each call; the SDK's own breadcrumb for it is enough.
        crumbs = [c for c in _values(event, "breadcrumbs") if c.get("category") != "httpx"]
        clean["breadcrumbs"] = {
            "values": [{**_pick(c, _CRUMB_KEYS), "data": _scrub_call_data(c.get("data"))} for c in crumbs]
        }
    if "spans" in event:
        clean["spans"] = [_scrub_span(span) for span in event["spans"] or []]
    return clean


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
