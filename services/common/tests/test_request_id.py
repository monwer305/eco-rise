"""Request ids: the caller's if valid, else new; echoed back; in every log record of the request."""

from __future__ import annotations

import asyncio
import json
import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from eco_common.errors import install_error_handlers
from eco_common.logging import ConsoleFormatter, JsonFormatter
from eco_common.request_id import (
    REQUEST_ID_HEADER,
    RequestIdMiddleware,
    current_request_id,
    request_id_headers,
)

log = logging.getLogger("eco.test.ids")


@pytest.fixture
def client() -> TestClient:
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)

    @app.get("/id")
    def seen() -> dict[str, object]:
        return {"id": current_request_id(), "forward": request_id_headers()}

    @app.get("/own-header")
    def own_header() -> object:
        from fastapi.responses import JSONResponse  # pylint: disable=import-outside-toplevel

        return JSONResponse({}, headers={REQUEST_ID_HEADER: "from-the-handler"})

    return TestClient(app)


def test_a_valid_id_is_kept_echoed_and_forwarded(client: TestClient) -> None:
    response = client.get("/id", headers={REQUEST_ID_HEADER: "abc-123_X.y"})
    assert response.headers[REQUEST_ID_HEADER] == "abc-123_X.y"
    assert response.json() == {"id": "abc-123_X.y", "forward": {REQUEST_ID_HEADER: "abc-123_X.y"}}


@pytest.mark.parametrize(
    "bad",
    [b"", b"a" * 129, b"has space", b"tab\there", b"semi;colon", b"a/b", b"ctl\x01char", "zero\u200bwidth".encode()],
)
def test_an_invalid_id_is_replaced(bad: bytes) -> None:
    # Raw ASGI, so the bytes reach the middleware exactly as given (no client normalising them).
    seen: list[str | None] = []
    sent: list[dict] = []

    async def app(scope, receive, send) -> None:  # type: ignore[no-untyped-def]
        seen.append(current_request_id())
        await send({"type": "http.response.start", "status": 200, "headers": []})

    async def send(message) -> None:  # type: ignore[no-untyped-def]
        sent.append(message)

    scope = {"type": "http", "headers": [(b"x-request-id", bad)]}
    asyncio.run(RequestIdMiddleware(app)(scope, None, send))  # type: ignore[arg-type]
    [(name, value)] = sent[0]["headers"]
    generated = value.decode("latin-1")
    assert name == b"x-request-id" and value != bad
    assert len(generated) == 32 and generated.isalnum()
    assert seen == [generated]


def test_an_unhandled_error_keeps_the_id_in_its_log_and_500(caplog: pytest.LogCaptureFixture) -> None:
    app = FastAPI()
    install_error_handlers(app)
    app.add_middleware(RequestIdMiddleware)

    @app.get("/boom")
    def boom() -> None:
        raise RuntimeError("handler failed")

    with caplog.at_level(logging.ERROR, logger="eco_common.errors"):
        response = TestClient(app, raise_server_exceptions=False).get("/boom", headers={REQUEST_ID_HEADER: "req-500"})
    assert response.status_code == 500
    assert response.headers[REQUEST_ID_HEADER] == "req-500"
    [record] = [r for r in caplog.records if r.getMessage() == "Unhandled error"]
    assert record.request_id == "req-500"
    assert json.loads(JsonFormatter().format(record))["request_id"] == "req-500"


def test_the_longest_valid_id_is_kept(client: TestClient) -> None:
    assert client.get("/id", headers={REQUEST_ID_HEADER: "a" * 128}).headers[REQUEST_ID_HEADER] == "a" * 128


def test_without_a_header_each_request_gets_its_own_id(client: TestClient) -> None:
    first = client.get("/id").headers[REQUEST_ID_HEADER]
    second = client.get("/id").headers[REQUEST_ID_HEADER]
    assert first != second


def test_the_response_carries_exactly_one_id(client: TestClient) -> None:
    response = client.get("/own-header", headers={REQUEST_ID_HEADER: "mine"})
    assert response.headers.get_list(REQUEST_ID_HEADER) == ["mine"]


def test_the_id_is_reset_after_the_request_even_if_it_fails() -> None:
    seen: list[str | None] = []

    async def app(scope, receive, send) -> None:  # type: ignore[no-untyped-def]
        seen.append(current_request_id())
        raise RuntimeError("handler failed")

    async def run() -> None:
        # Same task as the caller, so a missing reset would leak the id into the next request.
        scope = {"type": "http", "headers": [(b"x-request-id", b"first")]}
        with pytest.raises(RuntimeError):
            await RequestIdMiddleware(app)(scope, None, None)  # type: ignore[arg-type]
        seen.append(current_request_id())

    asyncio.run(run())
    assert seen == ["first", None]
    assert request_id_headers() == {}


def _record(message: str = "hello", **extra: object) -> logging.LogRecord:
    record = log.makeRecord(log.name, logging.INFO, __file__, 1, message, (), None, extra=extra or None)
    return record


def test_log_records_carry_the_request_id() -> None:
    app = FastAPI()
    app.add_middleware(RequestIdMiddleware)
    lines: list[str] = []

    @app.get("/log")
    def write_log() -> dict[str, str]:
        lines.append(JsonFormatter().format(_record(token="secret-value")))
        lines.append(ConsoleFormatter().format(_record()))
        return {}

    TestClient(app).get("/log", headers={REQUEST_ID_HEADER: "req-42"})
    payload = json.loads(lines[0])
    assert payload["request_id"] == "req-42"
    assert payload["token"] == "[redacted]"  # redaction still applies
    assert " request_id=req-42" in lines[1]


def test_outside_a_request_the_id_is_null() -> None:
    assert json.loads(JsonFormatter().format(_record()))["request_id"] is None
    assert "request_id" not in ConsoleFormatter().format(_record())


def test_an_explicit_request_id_extra_wins() -> None:
    assert json.loads(JsonFormatter().format(_record(request_id="explicit")))["request_id"] == "explicit"
