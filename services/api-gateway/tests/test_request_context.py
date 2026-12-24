"""The gateway's request id survives an unhandled error (log and 500 keep it)."""

from __future__ import annotations

import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.request_context import RequestContextMiddleware
from eco_common.errors import install_error_handlers


def test_an_unhandled_error_keeps_the_request_id(caplog: pytest.LogCaptureFixture) -> None:
    app = FastAPI()
    install_error_handlers(app)
    app.add_middleware(RequestContextMiddleware)

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("handler failed")

    with caplog.at_level(logging.ERROR, logger="eco_common.errors"):
        response = TestClient(app, raise_server_exceptions=False).get("/boom", headers={"X-Request-ID": "gw-500"})
    assert response.status_code == 500
    assert response.headers["X-Request-ID"] == "gw-500"
    [record] = [r for r in caplog.records if r.getMessage() == "Unhandled error"]
    assert record.request_id == "gw-500"
