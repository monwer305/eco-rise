from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app import health


@pytest.fixture(autouse=True)
def fresh_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health, "_cached", None)
    monkeypatch.setattr(health, "_inflight", None)
    monkeypatch.setattr(health, "_last_ok", None)


def test_liveness(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_deprecated_status_still_answers(client: TestClient) -> None:
    response = client.get("/status")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert client.get("/openapi.json").json()["paths"]["/status"]["get"]["deprecated"] is True


def test_readiness_checks_the_database(client: TestClient) -> None:
    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"database": "ok"}}


def test_readiness_fails_when_the_database_is_down_and_logs_no_driver_text(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # The real connection path, against a port nothing listens on (connection refused).
    monkeypatch.setattr(health, "_database_url", lambda: "postgresql+psycopg://probe_user:pw@127.0.0.1:1/auth")
    monkeypatch.setattr(health, "CACHE_SECONDS", 0.0)
    caplog.set_level(logging.DEBUG)
    for _ in range(3):
        response = client.get("/health/ready")
        assert response.status_code == 503
        assert response.json() == {"status": "degraded", "checks": {"database": "unavailable"}}
    assert "probe_user" not in response.text
    for text in ("Traceback", "probe_user", "127.0.0.1", "refused"):
        assert text not in caplog.text
    warnings = [r for r in caplog.records if r.getMessage() == "Readiness: database check failed"]
    assert len(warnings) == 1  # once per outage, not every probe
    assert client.get("/health").status_code == 200


def test_slow_database_runs_one_probe_on_one_thread(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, test_settings
) -> None:
    monkeypatch.setattr(test_settings, "HEALTH_DB_TIMEOUT_SECONDS", 0.2)
    monkeypatch.setattr(health, "CACHE_SECONDS", 0.0)  # every call wants a fresh check
    calls: list[str] = []
    release = threading.Event()

    def slow_probe(_timeout: float) -> bool:
        calls.append(threading.current_thread().name)
        release.wait(5)
        return True

    monkeypatch.setattr(health, "_probe", slow_probe)
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=10) as pool:
        responses = list(pool.map(lambda _: client.get("/health/ready"), range(10)))
    assert [r.status_code for r in responses] == [503] * 10
    assert time.monotonic() - started < 3
    assert len(calls) == 1  # the hung check is reused, never started again
    release.set()
    time.sleep(0.1)
    assert client.get("/health/ready").status_code == 200
    assert len(calls) == 2
    assert {name.split("_")[0] for name in calls} == {"auth-health"}


def test_result_is_cached_for_a_second(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[float] = []

    def probe(_timeout: float) -> bool:
        calls.append(time.monotonic())
        return True

    monkeypatch.setattr(health, "_probe", probe)
    for _ in range(20):
        assert client.get("/health/ready").status_code == 200
    assert len(calls) == 1


def test_responses_carry_the_request_id(client: TestClient) -> None:
    assert client.get("/health", headers={"X-Request-ID": "from-gateway-1"}).headers["X-Request-ID"] == "from-gateway-1"
    generated = client.get("/health", headers={"X-Request-ID": "not valid!"}).headers["X-Request-ID"]
    assert generated != "not valid!" and len(generated) == 32
