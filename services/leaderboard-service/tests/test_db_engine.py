"""The engine hides statement values from errors and tracebacks (they can hold personal data)."""

from __future__ import annotations

from types import SimpleNamespace

from app import db as app_db


def test_the_engine_hides_statement_values(monkeypatch):
    seen: dict = {}
    monkeypatch.setattr(app_db, "_engine", None)
    monkeypatch.setattr(app_db, "_session_factory", None)
    monkeypatch.setattr(app_db, "create_async_engine", lambda url, **kw: seen.update(kw) or SimpleNamespace())
    monkeypatch.setattr(app_db, "async_sessionmaker", lambda *a, **kw: None)
    app_db.get_engine()
    assert seen["hide_parameters"] is True
