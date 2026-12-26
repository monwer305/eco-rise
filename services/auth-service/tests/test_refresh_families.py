"""Refresh-token families (ADR 0008, known issue #15): reusing a token ends the session it came from."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import text

from app.auth import routes
from app.enums import AuditEventType
from app.models import AuditEvent, RefreshToken, utcnow
from app.services import refresh_tokens
from tests.test_refresh_races import REFUSED, _client, _during, _ending, _live, _login, _refresh, _register

V10 = Path(__file__).resolve().parents[1] / "db" / "migrations" / "V10__refresh_token_families.sql"


def _reuses(db_session) -> list[AuditEvent]:
    return db_session.query(AuditEvent).filter_by(event_type=AuditEventType.AUTH_REFRESH_REUSE.value).all()


def _later(monkeypatch, seconds: float) -> None:
    monkeypatch.setattr(refresh_tokens, "utcnow", lambda: utcnow() + timedelta(seconds=seconds))


def test_reuse_within_the_grace_is_a_401_and_the_session_lives_on(db_session, monkeypatch):
    first = _login(_register()).json()["refresh_token"]
    second = _refresh(first).json()["refresh_token"]
    _later(monkeypatch, 25)
    loser = _refresh(first)
    assert loser.status_code == 401 and loser.json() == REFUSED
    assert _refresh(second).status_code == 200
    assert _reuses(db_session) == []


@pytest.mark.parametrize(("grace", "later"), [(30, 60), (0, 0)])
def test_reuse_after_the_grace_ends_that_session_only(db_session, monkeypatch, test_settings, caplog, grace, later):
    monkeypatch.setattr(test_settings, "REFRESH_REUSE_GRACE_SECONDS", grace)
    email = _register()
    other_device = _login(email).json()["refresh_token"]
    first = _login(email).json()["refresh_token"]
    second = _refresh(first).json()["refresh_token"]
    newest = _refresh(second).json()["refresh_token"]
    _later(monkeypatch, later)

    for _ in range(3):
        reused = _refresh(first)
        assert reused.status_code == 401 and reused.json() == REFUSED

    assert _refresh(newest).status_code == 401
    assert _refresh(other_device).status_code == 200
    (event,) = _reuses(db_session)  # replaying it doesn't fill the audit log
    assert event.principal_email == email and event.details == {"reason": "rotated_token_reused"}
    assert not any(token in str(vars(record)) for record in caplog.records for token in (first, newest))


def test_a_deletion_racing_the_reuse_clears_its_audit_event(db_session, monkeypatch):
    email = _register()
    session = _login(email).json()
    _refresh(session["refresh_token"])
    delete = _ending("delete", db_session, email, session)
    _later(monkeypatch, 60)
    agent = {"user-agent": "x" * 1000}  # longer than the column: must not undo the revocation

    def reuse():
        return _client().post("/auth/refresh", json={"refresh_token": session["refresh_token"]}, headers=agent)

    reused, deleted = _during(monkeypatch, routes, "add_audit_event", reuse, delete, wait=1.5)

    assert (reused.status_code, deleted.status_code) == (401, 202)
    (event,) = _reuses(db_session)
    assert (event.principal_id, event.principal_email, event.ip_address, event.user_agent) == (None,) * 4


def test_a_token_revoked_by_logout_is_never_a_reuse(db_session, monkeypatch):
    token = _login(_register()).json()["refresh_token"]
    assert _client().post("/auth/logout", json={"refresh_token": token}).status_code == 204
    _later(monkeypatch, 3600)
    assert _refresh(token).status_code == 401
    assert _reuses(db_session) == []


def test_nothing_is_revoked_when_the_stored_hash_does_not_match(db_session, monkeypatch):
    first = _login(_register()).json()["refresh_token"]
    _refresh(first)
    db_session.query(RefreshToken).filter(RefreshToken.revoked.is_(True)).update({"token_hash": "other"})
    db_session.commit()
    _later(monkeypatch, 3600)
    assert _refresh(first).status_code == 401
    assert _client().post("/auth/logout", json={"refresh_token": first}).status_code == 204
    assert _live(db_session) == 1


def test_logout_with_a_token_that_was_just_rotated_ends_the_session(db_session):
    email = _register()
    first = _login(email).json()["refresh_token"]
    _login(email)
    second = _refresh(first).json()["refresh_token"]
    assert _client().post("/auth/logout", json={"refresh_token": first}).status_code == 204
    assert _refresh(second).status_code == 401
    assert _live(db_session) == 1  # the other login


def test_v10_gives_every_old_token_its_own_family(db_session):
    """The real migration on V9-shaped rows, in a temporary table that shadows the real one."""
    db_session.execute(text("CREATE TEMP TABLE refresh_tokens (jti text, revoked boolean) ON COMMIT DROP"))
    db_session.execute(text("INSERT INTO refresh_tokens VALUES ('a', false), ('b', true), ('c', true)"))
    for statement in V10.read_text().split(";\n"):
        if statement.strip():
            db_session.execute(text(statement))
    rows = db_session.execute(text("SELECT family_id, rotated_at FROM pg_temp.refresh_tokens")).all()
    db_session.rollback()
    assert len({row.family_id for row in rows}) == 3
    assert all(row.rotated_at is None for row in rows)


def test_old_tokens_still_work_and_old_rotations_are_not_a_reuse(db_session, monkeypatch):
    email = _register()
    live, rotated = (_login(email).json()["refresh_token"] for _ in range(2))
    _refresh(rotated)
    db_session.query(RefreshToken).update({"rotated_at": None})  # as rows from before V10
    db_session.commit()
    _later(monkeypatch, 3600)
    assert _refresh(rotated).status_code == 401
    assert _live(db_session) == 2 and _reuses(db_session) == []
    assert _refresh(live).status_code == 200
