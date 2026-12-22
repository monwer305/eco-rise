from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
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


@pytest.fixture(autouse=True)
def _restore_server_port():
    port = observability._server_port
    yield
    observability._server_port = port
