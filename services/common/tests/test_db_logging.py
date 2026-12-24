"""Session helpers never log database credentials, and an HTTP error isn't logged as an error."""

from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from eco_common import db
from eco_common.db import get_async_session, get_sync_session, safe_url

URL = "postgresql+psycopg://svc_user:Sup3r-S3cret@db.internal:5432/svc"
POOL = {"pool_size": 1, "max_overflow": 0, "pool_timeout": 1, "pool_recycle": 60}


class _Session:
    def commit(self) -> None: ...
    def rollback(self) -> None: ...
    def close(self) -> None: ...


class _AsyncSession:
    async def commit(self) -> None: ...
    async def rollback(self) -> None: ...
    async def close(self) -> None: ...


@pytest.fixture
def stub_pools(monkeypatch):
    """Pools whose sessions need no database (so no driver or server)."""
    monkeypatch.setitem(db._sync_pools, URL, SimpleNamespace(session_factory=_Session))  # pylint: disable=protected-access
    monkeypatch.setitem(db._async_pools, URL, SimpleNamespace(session_factory=_AsyncSession))  # pylint: disable=protected-access


def _records_text(caplog) -> str:
    return "\n".join(f"{r.getMessage()} {r.__dict__} {r.exc_text or ''}" for r in caplog.records)


def test_safe_url_masks_the_password():
    assert "Sup3r-S3cret" not in safe_url(URL)
    assert safe_url(URL) == "postgresql+psycopg://svc_user:***@db.internal:5432/svc"
    assert safe_url("not a url") == "<unparseable database url>"


def test_a_failing_sync_session_logs_no_password(stub_pools, caplog):
    caplog.set_level(logging.DEBUG, logger="eco_common.db")
    with pytest.raises(RuntimeError):
        with get_sync_session(URL, **POOL):
            raise RuntimeError("boom")

    errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert errors and errors[0].getMessage() == "Sync session rolled back"
    assert "Sup3r-S3cret" not in _records_text(caplog)


def test_an_http_error_in_a_sync_session_is_not_an_error_record(stub_pools, caplog):
    caplog.set_level(logging.DEBUG, logger="eco_common.db")
    with pytest.raises(HTTPException):
        with get_sync_session(URL, **POOL):
            raise HTTPException(status_code=401, detail="Authentication failed")

    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert "Sup3r-S3cret" not in _records_text(caplog)


@pytest.mark.asyncio
async def test_async_sessions_log_no_password_and_http_errors_quietly(stub_pools, caplog):
    caplog.set_level(logging.DEBUG, logger="eco_common.db")
    with pytest.raises(HTTPException):
        async with get_async_session(URL, echo=False, **POOL):
            raise HTTPException(status_code=404, detail="Not found")
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]

    with pytest.raises(RuntimeError):
        async with get_async_session(URL, echo=False, **POOL):
            raise RuntimeError("boom")
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR] == ["Async session rolled back"]
    assert "Sup3r-S3cret" not in _records_text(caplog)


def test_a_database_error_logs_no_statement_values(tmp_path, caplog):
    """An IntegrityError quotes the row's values unless the engine hides them (an email on register)."""
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    url = f"sqlite:///{tmp_path / 'hide.db'}"
    email = "secret.person@example.com"
    caplog.set_level(logging.DEBUG, logger="eco_common.db")
    try:
        with get_sync_session(url, **POOL) as session:
            session.execute(text("CREATE TABLE users (email TEXT UNIQUE)"))
        with pytest.raises(IntegrityError) as raised:
            with get_sync_session(url, **POOL) as session:
                for _ in range(2):
                    session.execute(text("INSERT INTO users (email) VALUES (:email)"), {"email": email})
    finally:
        db.dispose_sync_pool(url)

    assert email not in str(raised.value)
    formatter = logging.Formatter()
    logged = [r for r in caplog.records if r.getMessage() == "Sync session rolled back"]
    assert logged and logged[0].exc_info
    for record in caplog.records:
        traceback = formatter.formatException(record.exc_info) if record.exc_info else ""
        assert email not in f"{formatter.format(record)} {record.__dict__} {traceback}"


def test_the_async_pool_hides_statement_values(monkeypatch):
    seen: dict = {}
    monkeypatch.setattr(db, "create_async_engine", lambda url, **kw: seen.update(kw) or SimpleNamespace())
    db._AsyncPool(URL, echo=False, **POOL)  # pylint: disable=protected-access
    assert seen["hide_parameters"] is True
