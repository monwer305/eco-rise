from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app import health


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


def _database_down(*_args: object, **_kwargs: object) -> None:
    raise OperationalError("SELECT 1", {}, Exception("connection refused to db.internal as auth_user"))


def test_readiness_fails_when_the_database_is_down(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(health, "get_sync_session", _database_down)
    response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "degraded", "checks": {"database": "unavailable"}}
    # The driver's message (host, user) reaches neither the body nor the logs.
    assert "db.internal" not in response.text
    assert "db.internal" not in caplog.text
    # Liveness doesn't depend on the database.
    assert client.get("/health").status_code == 200


def test_readiness_fails_when_the_database_is_slow(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, test_settings
) -> None:
    monkeypatch.setattr(test_settings, "HEALTH_DB_TIMEOUT_SECONDS", 0.2)
    monkeypatch.setattr(health, "_database_answers", lambda _timeout: time.sleep(1))
    started = time.monotonic()
    response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["checks"]["database"] == "unavailable"
    assert time.monotonic() - started < 0.9
