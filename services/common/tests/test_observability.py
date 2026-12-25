from __future__ import annotations

import json
import logging
import uuid
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY

from eco_common import observability
from eco_common.observability import init_error_tracking, install_metrics


def _count(**labels) -> float:
    return REGISTRY.get_sample_value("ecorise_http_requests_total", labels) or 0.0


def test_requests_are_counted_by_route_template_not_raw_path():
    app = FastAPI()
    install_metrics(app, "svc-a", SimpleNamespace(METRICS_PORT=None))

    @app.get("/v1/things/{thing_id}")
    def thing(thing_id: str):
        return {"id": thing_id}

    client = TestClient(app)
    before = _count(service="svc-a", method="GET", route="/v1/things/{thing_id}", status="200")
    client.get("/v1/things/1")
    client.get("/v1/things/2")
    assert _count(service="svc-a", method="GET", route="/v1/things/{thing_id}", status="200") == before + 2
    # No series per id
    assert REGISTRY.get_sample_value(
        "ecorise_http_requests_total", {"service": "svc-a", "method": "GET", "route": "/v1/things/1", "status": "200"}
    ) is None

    client.get("/nowhere")
    assert _count(service="svc-a", method="GET", route="unmatched", status="404") >= 1


def test_server_errors_are_counted_as_500():
    app = FastAPI()
    install_metrics(app, "svc-b", SimpleNamespace(METRICS_PORT=None))

    @app.get("/boom")
    def boom():
        raise RuntimeError("x")

    TestClient(app, raise_server_exceptions=False).get("/boom")
    assert _count(service="svc-b", method="GET", route="/boom", status="500") == 1


def test_no_metrics_server_without_a_port(monkeypatch):
    started = []
    monkeypatch.setattr(observability, "start_http_server", lambda port: started.append(port))
    monkeypatch.setattr(observability, "_server_port", None)
    install_metrics(FastAPI(), "svc-c", SimpleNamespace(METRICS_PORT=None))
    assert started == []
    install_metrics(FastAPI(), "svc-c", SimpleNamespace(METRICS_PORT=9000))
    install_metrics(FastAPI(), "svc-c", SimpleNamespace(METRICS_PORT=9000))  # once per process
    assert started == [9000]


def test_error_tracking_is_off_without_a_dsn():
    assert init_error_tracking("svc", SimpleNamespace(SENTRY_DSN=None)) is False


def test_error_tracking_sends_no_personal_data(monkeypatch):
    import sentry_sdk

    calls = {}
    monkeypatch.setattr(sentry_sdk, "init", lambda **kwargs: calls.update(kwargs))
    monkeypatch.setattr(sentry_sdk, "set_tag", lambda *args: None)
    settings = SimpleNamespace(SENTRY_DSN="https://key@example.invalid/1", ENVIRONMENT="staging", SENTRY_TRACES_SAMPLE_RATE=0.1)

    assert init_error_tracking("activity-service", settings) is True
    assert calls["send_default_pii"] is False
    assert calls["environment"] == "staging" and calls["server_name"] == "activity-service"

    event = {"request": {"url": "/v1/x", "headers": {"authorization": "Bearer t"}, "data": {"password": "p"}, "cookies": {}}}
    scrubbed = calls["before_send"](event, {})
    assert scrubbed["request"] == {"url": "/v1/x"}


@pytest.fixture
def sentry_events(monkeypatch):
    """The real Sentry SDK, started by init_error_tracking, with events kept instead of sent."""
    import sentry_sdk
    from sentry_sdk.transport import Transport

    events: list[dict] = []

    class KeepEvents(Transport):
        def capture_envelope(self, envelope):
            events.extend(json.loads(i.payload.get_bytes()) for i in envelope.items)

    real_init = sentry_sdk.init
    monkeypatch.setattr(sentry_sdk, "init", lambda **kwargs: real_init(transport=KeepEvents, **kwargs))
    init_error_tracking("svc", SimpleNamespace(SENTRY_DSN="https://key@example.invalid/1", SENTRY_TRACES_SAMPLE_RATE=1.0))
    yield events
    sentry_sdk.get_client().close()
    sentry_sdk.get_global_scope().set_client(None)


@pytest.mark.parametrize(("path", "status"), [("/crash", 500), ("/handled", 503)])
def test_events_and_traces_never_carry_secrets(sentry_events, caplog, path, status):
    caplog.set_level(logging.INFO)  # so httpx logs its full URLs
    app = FastAPI()

    def call_downstream(payload: dict):
        headers = {"X-Internal-Secret": payload["secret"]}
        logging.getLogger("downstream").info("Calling downstream")  # becomes a breadcrumb
        with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200))) as http:
            http.get("http://auth/internal/users/profiles", params={"ids": payload["secret"]})
        raise ConnectionError(f"no answer to {len(headers)} header(s)")

    @app.post("/crash")
    def crash(payload: dict):
        call_downstream(payload)

    @app.post("/handled")
    def handled(payload: dict):
        try:
            call_downstream(payload)
        except ConnectionError as exc:
            raise HTTPException(503, "Try again later") from exc

    secret = uuid.uuid4().hex  # not a literal: events quote source lines
    client = TestClient(app, raise_server_exceptions=False)
    response = client.post(f"{path}?q={secret}", json={"secret": secret}, headers={"X-Internal-Secret": secret})
    assert response.status_code == status
    errors = [e for e in sentry_events if "exception" in e]
    traces = [e for e in sentry_events if e.get("type") == "transaction"]
    assert errors, "a handled 5xx is captured too"
    assert [s for t in traces for s in t["spans"] if s["op"] == "http.client"]
    crumbs = [c for e in errors for c in e["breadcrumbs"]["values"]]
    assert {"downstream", "httplib"} <= {c["category"] for c in crumbs}  # kept, without the query
    frames = [f for e in errors for x in e["exception"]["values"] for f in x["stacktrace"]["frames"]]
    assert frames and not [f for f in frames if "vars" in f]
    assert secret not in json.dumps(sentry_events)  # request, breadcrumbs, spans, extra, messages


@pytest.fixture(autouse=True)
def _restore_server_port():
    port = observability._server_port
    yield
    observability._server_port = port
