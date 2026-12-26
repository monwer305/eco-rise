"""Refresh and login racing each other, a password change, a logout or a deletion (known issue #16):
one token has one winner, and no session outlives what ended it. Real threads, real Postgres."""

from __future__ import annotations

import threading
import uuid

import pytest
from fastapi.testclient import TestClient

from app.auth import routes
from app.models import AuditEvent, RefreshToken, User
from app.users import routes as user_routes
from app.utils.jwt import create_reset_token

PASSWORD = "Passphrase!1"
NEW_PASSWORD = "Changed!Pass2"
REFUSED = {"error": {"code": "unauthorized", "message": "Authentication failed"}}


def _client() -> TestClient:
    from app.main import app

    return TestClient(app)  # without `with`: the lifespan's shutdown disposes the pools


def _register() -> str:
    email = f"family_{uuid.uuid4().hex}@example.com"
    assert _client().post("/auth/register", json={"email": email, "password": PASSWORD}).status_code == 201
    return email


def _login(email: str, password: str = PASSWORD):
    return _client().post("/auth/login", json={"email": email, "password": password})


def _refresh(token: str):
    return _client().post("/auth/refresh", json={"refresh_token": token})


def _live(db_session) -> int:
    db_session.expire_all()
    return db_session.query(RefreshToken).filter(RefreshToken.revoked.is_(False)).count()


def test_simultaneous_refreshes_have_exactly_one_winner(db_session, monkeypatch):
    token = _login(_register()).json()["refresh_token"]
    barrier = threading.Barrier(6)
    real = routes.find_refresh_token
    responses = []

    def slow_find(*args):
        found = real(*args)
        threading.Event().wait(0.1)  # everyone who can has read the token before anyone commits
        return found

    monkeypatch.setattr(routes, "find_refresh_token", slow_find)

    def run() -> None:
        barrier.wait(10)
        responses.append(_refresh(token))

    threads = [threading.Thread(target=run) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert sorted(r.status_code for r in responses) == [200] + [401] * 5
    assert _live(db_session) == 1
    winner = next(r for r in responses if r.status_code == 200)
    assert _refresh(winner.json()["refresh_token"]).status_code == 200


def _ending(name: str, db_session, email: str, session: dict[str, str]):
    """A request that ends the session, ready to send."""
    auth = {"Authorization": f"Bearer {session['access_token']}"}
    user = db_session.query(User).filter(User.email == email).one()
    reset = create_reset_token(str(user.id), email, user.password_hash)
    db_session.rollback()
    calls = {
        "reset": ("POST", "/auth/reset-password", {"token": reset, "new_password": NEW_PASSWORD}),
        "change": ("PATCH", "/users/me", {"password": NEW_PASSWORD, "current_password": PASSWORD}),
        "logout": ("POST", "/auth/logout", {"refresh_token": session["refresh_token"]}),
        "logout-all": ("POST", "/auth/logout-all", None),
        "delete": ("DELETE", "/users/me", {"password": PASSWORD}),
    }
    method, path, body = calls[name]
    return lambda: _client().request(method, path, json=body, headers=auth)


def _during(monkeypatch, module, function: str, first, second, wait: float):
    """Runs ``first``; once it has called ``function``, runs ``second`` meanwhile, giving it
    ``wait`` seconds to finish before ``first`` goes on. Returns both responses."""
    real, reached, finished, results = getattr(module, function), threading.Event(), threading.Event(), {}

    def paused(*args, **kwargs):
        value = real(*args, **kwargs)
        if not reached.is_set():  # only the first call: `second` starts after it
            reached.set()
            finished.wait(wait)
        return value

    def run_second() -> None:
        assert reached.wait(10)
        results["second"] = second()
        finished.set()

    monkeypatch.setattr(module, function, paused)
    threads = [threading.Thread(target=lambda: results.update(first=first())), threading.Thread(target=run_second)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    return results["first"], results["second"]


@pytest.mark.parametrize("ending", ["reset", "change", "logout", "logout-all", "delete"])
def test_a_refresh_in_flight_leaves_no_live_token(db_session, monkeypatch, ending):
    email = _register()
    session = _login(email).json()
    end = _ending(ending, db_session, email, session)

    refreshed, ended = _during(
        monkeypatch, routes, "create_refresh_token", lambda: _refresh(session["refresh_token"]), end, wait=1.5
    )

    assert (refreshed.status_code, ended.is_success) == (200, True), ended.text
    assert _live(db_session) == 0
    assert _refresh(refreshed.json()["refresh_token"]).status_code == 401


@pytest.mark.parametrize(("ending", "module"), [("reset", routes), ("change", user_routes), ("logout-all", routes)])
def test_a_refresh_that_starts_during_a_revocation_is_refused(db_session, monkeypatch, ending, module):
    email = _register()
    session = _login(email).json()
    end = _ending(ending, db_session, email, session)

    ended, refreshed = _during(
        monkeypatch, module, "revoke_refresh_tokens", end, lambda: _refresh(session["refresh_token"]), wait=1
    )

    assert (ended.is_success, refreshed.status_code) == (True, 401)
    assert _live(db_session) == 0


@pytest.mark.parametrize("ending", ["reset", "change", "delete"])
def test_a_login_in_flight_with_the_old_password_is_refused(db_session, monkeypatch, ending):
    email = _register()
    end = _ending(ending, db_session, email, _login(email).json())

    login, ended = _during(monkeypatch, routes, "verify_password", lambda: _login(email), end, wait=10)

    assert ended.is_success, ended.text
    assert login.status_code == 401 and login.json() == REFUSED
    assert _live(db_session) == 0
    (event,) = [e for e in db_session.query(AuditEvent) if e.details == {"reason": "account_changed"}]
    person = (event.principal_id, event.principal_email, event.ip_address, event.user_agent)
    if ending == "delete":  # the deletion cleared their events: this later one must not name them
        assert person == (None, None, None, None)
    else:
        assert None not in person and event.principal_email == email


@pytest.mark.parametrize("switch_off", [{"disabled": True}, {"is_active": False}])
def test_an_account_disabled_during_a_login_gets_no_session(db_session, monkeypatch, switch_off):
    email = _register()

    def disable() -> None:
        db_session.query(User).filter(User.email == email).update(switch_off)
        db_session.commit()

    login, _ = _during(monkeypatch, routes, "verify_password", lambda: _login(email), disable, wait=10)
    assert login.status_code == 401
    assert _live(db_session) == 0
