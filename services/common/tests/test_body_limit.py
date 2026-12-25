"""Request bodies over the limit are a 413, however they are sent (eco_common.body_limit)."""

from __future__ import annotations

import asyncio
import logging
from types import SimpleNamespace

import pytest
from fastapi import Depends, FastAPI, Request
from fastapi.responses import Response

from eco_common.body_limit import BodyLimitMiddleware
from eco_common.errors import install_error_handlers
from eco_common.logging import ConsoleFormatter
from eco_common.observability import init_error_tracking
from eco_common.request_id import RequestIdMiddleware

LIMIT = 100
REFUSAL = b'{"error":{"code":"body_too_large","message":"The request body is too large"}}'


def _app() -> FastAPI:
    app = FastAPI()
    install_error_handlers(app)
    app.add_middleware(BodyLimitMiddleware, max_bytes=LIMIT, route_limits={("PUT", "/big"): 3 * LIMIT})
    app.add_middleware(RequestIdMiddleware)

    @app.post("/json/{item_id}")
    def parsed(item_id: str, payload: list[int]) -> int:
        return len(payload)

    @app.api_route("/big", methods=["PUT", "POST"])
    @app.put("/big/{rest}")
    async def raw(request: Request) -> int:
        return len(await request.body())

    @app.post("/swallows")
    async def swallows(request: Request) -> str:
        try:
            await request.body()
        except Exception:  # pylint: disable=broad-except
            pass
        return "fine"

    @app.post("/started")
    async def started() -> Response:
        class Echo(Response):
            async def __call__(self, scope, receive, send) -> None:
                await send({"type": "http.response.start", "status": 200, "headers": []})
                while True:
                    body = (await receive())["body"]
                    await send({"type": "http.response.body", "body": body, "more_body": True})

        return Echo()

    async def broken_cleanup():
        try:
            yield
        finally:
            raise KeyError("private detail")

    @app.post("/cleanup/{item_id}", dependencies=[Depends(broken_cleanup)])
    async def cleanup(request: Request) -> int:
        return len(await request.body())

    @app.post("/bug")
    async def bug() -> None:
        raise RuntimeError("a real bug")

    return app


def _call(app, path: str, chunks: list[bytes], *lengths: bytes, method: str = "POST"):
    """Raw ASGI, so headers and chunks arrive exactly as given: (messages sent, chunks read)."""
    sent: list[dict] = []
    left = list(chunks)

    async def receive() -> dict:
        if not left:
            await asyncio.sleep(3600)  # nothing more comes: like a quiet connection
        return {"type": "http.request", "body": left.pop(0), "more_body": bool(left)}

    async def send(message) -> None:
        sent.append(message)

    headers = [(b"content-type", b"application/json"), (b"x-request-id", b"req-1")]
    headers += [(b"content-length", length) for length in lengths]
    scope = {"type": "http", "method": method, "path": path, "headers": headers, "query_string": b"", "http_version": "1.1"}
    asyncio.run(asyncio.wait_for(app(scope, receive, send), 10))
    return sent, len(chunks) - len(left)


def _status(sent: list[dict]) -> int:
    [start] = [m for m in sent if m["type"] == "http.response.start"]  # exactly one response
    return start["status"]


def _assert_refused(sent: list[dict]) -> None:
    assert _status(sent) == 413
    assert b"".join(m.get("body", b"") for m in sent) == REFUSAL
    assert (b"x-request-id", b"req-1") in sent[0]["headers"]


def _json(size: int) -> bytes:
    return b"[1" + b" " * (size - 3) + b"]"


@pytest.mark.parametrize("length", [b"101", b"0101", b"9" * 5000])
def test_a_declared_length_over_the_limit_is_refused_unread(length: bytes, caplog) -> None:
    with caplog.at_level(logging.WARNING, logger="eco_common.body_limit"):
        sent, read = _call(_app(), "/json/some-id", [_json(101)], length)
    _assert_refused(sent)
    assert read == 0
    [record] = caplog.records
    assert (record.route, record.limit_bytes) == ("/json/{item_id}", LIMIT)
    assert "some-id" not in str(vars(record))


# None declared, malformed, or a lie: only what arrives counts.
@pytest.mark.parametrize("lengths", [[], [b"abc"], [b"-1"], [b""], [b"\xb2"], [b"1e9"], [b"5"]])
def test_received_bytes_are_counted(lengths: list[bytes], caplog, monkeypatch) -> None:
    monkeypatch.setattr(caplog.handler, "formatter", ConsoleFormatter())  # adds the request id
    body = _json(LIMIT)
    sent, _ = _call(_app(), "/json/x", [body[:60], body[60:]], *lengths)
    assert _status(sent) == 200  # exactly at the limit

    with caplog.at_level(logging.WARNING, logger="eco_common.body_limit"):
        sent, read = _call(_app(), "/json/x", [body[:60], body[60:] + b" ", b" " * 60, b" "], *lengths)
    _assert_refused(sent)
    assert read == 2  # cut off at once, the rest is never read
    assert [r.received_bytes for r in caplog.records] == [LIMIT + 1]
    assert "request_id=req-1" in caplog.text


def test_a_declared_length_at_the_limit_passes() -> None:
    sent, _ = _call(_app(), "/json/x", [_json(LIMIT)], b"100")
    assert _status(sent) == 200


def test_a_handler_that_hides_the_cut_off_still_gives_a_413() -> None:
    _assert_refused(_call(_app(), "/swallows", [b"x" * 101])[0])


def test_no_second_response_once_one_started() -> None:
    sent, _ = _call(_app(), "/started", [b"x" * 60, b"y" * 60])
    assert _status(sent) == 200
    assert [m["body"] for m in sent[1:]] == [b"x" * 60]
    assert sent[-1]["more_body"]  # left unfinished, so the server drops the connection


def test_a_route_limit_is_for_that_exact_method_and_path() -> None:
    big = [b"x" * 250]
    assert _status(_call(_app(), "/big", big, b"250", method="PUT")[0]) == 200
    # Its declared length is the route's own business; what arrives is still bounded.
    assert _status(_call(_app(), "/big", [b"x"], b"9999", method="PUT")[0]) == 200
    _assert_refused(_call(_app(), "/big", [b"x" * 301], method="PUT")[0])
    for method, path in (("POST", "/big"), ("PUT", "/big/"), ("PUT", "/big/more")):
        _assert_refused(_call(_app(), path, big, b"250", method=method)[0])


def test_a_fault_after_the_cut_off_is_logged_by_type_only(caplog) -> None:
    with caplog.at_level(logging.ERROR, logger="eco_common.body_limit"):
        for path in ("/json/x", "/swallows", "/started"):  # the cut-off itself is no fault
            _call(_app(), path, [b"x" * 60, b"y" * 60])
        assert caplog.records == []
        _assert_refused(_call(_app(), "/cleanup/some-id", [b"x" * 101])[0])
    [record] = caplog.records
    assert (record.error_type, record.route, record.exc_info) == ("KeyError", "/cleanup/{item_id}", None)
    assert "private detail" not in str(vars(record)) and "some-id" not in str(vars(record))


def test_other_errors_are_not_hidden() -> None:
    with pytest.raises(RuntimeError, match="a real bug"):
        _call(_app(), "/bug", [b""])


@pytest.mark.parametrize("scope_type", ["lifespan", "websocket"])
def test_other_scopes_pass_through_untouched(scope_type: str) -> None:
    seen: list[tuple] = []

    async def app(*args) -> None:
        seen.append(args)

    args = ({"type": scope_type}, object(), object())
    asyncio.run(BodyLimitMiddleware(app, max_bytes=1)(*args))  # type: ignore[arg-type]
    assert seen == [args]


def test_error_tracking_sees_no_crash(monkeypatch) -> None:
    import sentry_sdk

    events: list[dict] = []
    real_init = sentry_sdk.init
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: real_init(**{**kw, "before_send": lambda e, _: events.append(e)}))
    init_error_tracking("svc", SimpleNamespace(SENTRY_DSN="https://key@example.invalid/1"))
    try:
        for path in ("/json/x", "/swallows", "/started"):
            _call(_app(), path, [b"x" * 60, b"y" * 60])
        assert events == []
        with pytest.raises(RuntimeError):
            _call(_app(), "/bug", [b""])
        assert events  # tracking was on
    finally:
        sentry_sdk.get_client().close()
        sentry_sdk.get_global_scope().set_client(None)
