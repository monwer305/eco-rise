"""Changing the password needs the current one (known issue #65), and a login does the same work
whether or not the account exists (#64)."""

from __future__ import annotations

import json
import uuid

import pytest

from app.enums import AuditEventType
from app.models import AuditEvent, User
from app.users import routes as user_routes
from app.utils import security
from app.utils.jwt import create_reset_token
from tests.test_refresh_races import NEW_PASSWORD, PASSWORD, REFUSED, _client, _during, _ending, _live, _login, _register


@pytest.fixture()
def person():
    """(email, headers) of someone logged in, named Before."""
    email = _register()
    auth = {"Authorization": f"Bearer {_login(email).json()['access_token']}"}
    assert _client().patch("/users/me", headers=auth, json={"display_name": "Before"}).status_code == 200
    return email, auth


def _change(auth: dict[str, str], **body: str):
    return _client().patch("/users/me", headers=auth, json={"password": NEW_PASSWORD, **body})


def _events(db_session) -> list[tuple]:
    kinds = (AuditEventType.AUTH_PASSWORD_CHANGE_SUCCESS.value, AuditEventType.AUTH_PASSWORD_CHANGE_FAILURE.value)
    events = db_session.query(AuditEvent).filter(AuditEvent.event_type.in_(kinds)).order_by(AuditEvent.created_at)
    return [(e.event_type.rsplit(".", 1)[1], e.success, e.principal_email, e.details) for e in events]


@pytest.mark.parametrize(
    ("body", "status", "code", "audited"),
    [
        ({}, 400, "current_password_required", False),
        ({"password": "weak"}, 400, "current_password_required", False),
        ({"password": "weak", "current_password": "Wrong!Pass1"}, 400, "weak_password", False),
        ({"current_password": "Wrong!Pass1"}, 403, "current_password_wrong", True),
        ({"current_password": ""}, 403, "current_password_wrong", True),
        ({"current_password": "x" * 5000}, 403, "current_password_wrong", True),
        ({"current_password": "nul\0"}, 403, "current_password_wrong", True),
    ],
)
def test_a_refused_change_applies_nothing(db_session, person, body, status, code, audited):
    email, auth = person
    refused = _change(auth, display_name="After", visibility="public", **body)
    assert (refused.status_code, refused.json()["error"]["code"]) == (status, code)
    me = _client().get("/users/me", headers=auth).json()
    assert (me["display_name"], me["visibility"]) == ("Before", "anonymous")
    assert _live(db_session) == 1 and _login(email).status_code == 200
    failure = ("failure", False, email, {"reason": "wrong_current_password"})
    assert _events(db_session) == ([failure] if audited else [])


def test_the_right_current_password_changes_it_and_is_audited(db_session, person):
    email, auth = person
    assert _change(auth, current_password=PASSWORD, display_name="After").status_code == 200
    assert _client().get("/users/me", headers=auth).json()["display_name"] == "After"
    assert _login(email).status_code == 401 and _login(email, NEW_PASSWORD).status_code == 200
    assert _events(db_session) == [("success", True, email, None)]


def test_current_password_alone_is_ignored(db_session, person):
    _, auth = person
    renamed = _client().patch("/users/me", headers=auth, json={"display_name": "After", "current_password": "no"})
    assert renamed.status_code == 200
    assert _live(db_session) == 1 and _events(db_session) == []


def test_tries_are_limited_per_person_apart_from_logins(person, test_settings):
    email, auth = person
    limit = test_settings.RATE_LIMIT_LOGIN_REQUESTS
    for _ in range(limit + 2):  # not a try: the current password isn't looked at
        assert _change(auth, password="weak", current_password=PASSWORD).status_code == 400
    assert {_change(auth, current_password="Wrong!Pass1").status_code for _ in range(limit)} == {403}
    refused = _change(auth, current_password=PASSWORD)
    assert refused.status_code == 429 and 1 <= int(refused.headers["Retry-After"]) <= 60
    assert _login(email).status_code == 200


@pytest.mark.parametrize("other", ["reset", "change", "delete"])
def test_a_password_that_changed_meanwhile_is_no_longer_the_current_one(db_session, monkeypatch, other):
    email = _register()
    session = _login(email).json()
    first = _ending(other, db_session, email, session)
    auth = {"Authorization": f"Bearer {session['access_token']}"}

    def late():
        return _change(auth, password="Too!Late3", current_password=PASSWORD)

    refused, done = _during(monkeypatch, user_routes, "hash_password", late, first, wait=10)

    assert done.is_success, done.text
    assert refused.status_code == (404 if other == "delete" else 403)
    assert _login(email, "Too!Late3").status_code == 401
    assert _login(email, NEW_PASSWORD).status_code == (401 if other == "delete" else 200)
    late_events = [e for e in _events(db_session) if e[0] == "failure"]
    if other == "delete":  # nothing about someone who is gone
        assert late_events == []
    else:  # not "wrong": the person sees this in their export
        assert late_events == [("failure", False, email, {"reason": "password_changed_meanwhile"})]


def test_password_tries_on_change_and_deletion_share_one_limit(db_session, person, test_settings):
    email, auth = person

    def delete(password: str):
        return _client().request("DELETE", "/users/me", headers=auth, json={"password": password})

    limit = test_settings.RATE_LIMIT_LOGIN_REQUESTS
    assert delete("Wrong!Pass1").status_code == 401
    assert {_change(auth, current_password="Wrong!Pass1").status_code for _ in range(limit - 1)} == {403}
    assert delete(PASSWORD).status_code == 429
    assert _change(auth, current_password=PASSWORD).status_code == 429
    kind = AuditEventType.AUTH_ACCOUNT_DELETION_FAILURE.value
    (event,) = db_session.query(AuditEvent).filter(AuditEvent.event_type == kind)
    assert (event.principal_email, event.success, event.details) == (email, False, {"reason": "wrong_password"})


# --- passwords bcrypt can't take (#73) ---

UNUSABLE = ["Aa1!nul\0nul", "Aa1!half\ud800pair"]


def _send(method: str, path: str, body: dict, headers: dict[str, str] | None = None):
    # As ASCII JSON escapes: httpx's own encoding can't send half a surrogate pair.
    headers = {"content-type": "application/json", **(headers or {})}
    return _client().request(method, path, content=json.dumps(body), headers=headers)


@pytest.mark.parametrize("password", UNUSABLE)
def test_a_new_password_bcrypt_cannot_take_is_weak_password(db_session, person, password):
    email, auth = person
    user_id = db_session.query(User.id).filter(User.email == email).scalar()
    hashed = db_session.query(User.password_hash).filter(User.email == email).scalar()
    db_session.rollback()
    answers = [
        _send("POST", "/auth/register", {"email": f"{uuid.uuid4().hex}@example.com", "password": password}),
        _send("POST", "/auth/reset-password",
              {"token": create_reset_token(str(user_id), email, hashed), "new_password": password}),
        _send("PATCH", "/users/me", {"password": password, "current_password": PASSWORD}, auth),
    ]
    assert [(a.status_code, a.json()["error"]["code"]) for a in answers] == [(400, "weak_password")] * 3
    assert "Aa1!" not in "".join(a.text for a in answers)
    assert _login(email).status_code == 200


# --- login (#64) ---


def test_an_unknown_email_costs_a_login_the_same_bcrypt_work(monkeypatch):
    email = _register()
    real, hashes = security.pwd_ctx.verify, []

    def spy(plain: str, hashed: str) -> bool:
        hashes.append(hashed)
        return real(plain, hashed)

    monkeypatch.setattr(security.pwd_ctx, "verify", spy)
    made = []
    monkeypatch.setattr(security.pwd_ctx, "hash", lambda _password: made.append(1))
    for who in (email, "nobody@example.com", "nobody.else@example.com"):
        assert _login(who, "Wrong!Pass1").json() == REFUSED
    known, unknown, unknown_too = hashes  # one each
    assert known != unknown == unknown_too and made == []  # the dummy isn't made per request
    assert known.split("$")[1:3] == unknown.split("$")[1:3]  # same algorithm and cost


@pytest.mark.parametrize("password", [*UNUSABLE, "x" * 5000])
def test_a_password_bcrypt_cannot_take_is_the_same_401(password):
    for who in (_register(), "nobody@example.com"):
        answer = _send("POST", "/auth/login", {"email": who, "password": password})
        assert (answer.status_code, answer.json()) == (401, REFUSED)


@pytest.mark.parametrize("stored", [None, "", "!"])
def test_no_usable_hash_never_matches(stored):
    assert not security.verify_password("anything", stored)
