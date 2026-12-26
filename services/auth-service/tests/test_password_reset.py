"""Password reset links work once (known issue #9): the token is bound to the password hash."""

from __future__ import annotations

import datetime
import re
import threading
import time
import uuid

import jwt
from fastapi.testclient import TestClient

from app.enums import AuditEventType
from app.models import AuditEvent, RefreshToken, User
from app.utils import jwt as jwt_utils
from app.utils.security import password_fingerprint

PASSWORD = "Passphrase!1"
INVALID = {"error": {"code": "bad_request", "message": "Authentication failed"}}


def _register(client: TestClient) -> tuple[str, str]:
    email = f"reset_{uuid.uuid4().hex}@example.com"
    created = client.post("/auth/register", json={"email": email, "password": PASSWORD})
    assert created.status_code == 201, created.text
    return created.json()["id"], email


def _reset_link_token(client: TestClient, email: str, sent_emails: list) -> str:
    """Ask for a reset link, the way a person does, and take the token from the email."""
    assert client.post("/auth/forgot-password", json={"email": email}).status_code == 200
    to, subject, body = sent_emails[-1]
    assert to == email and "Reset" in subject
    match = re.search(r"/reset-password\?token=([\w\-.]+)", body)
    assert match, body
    return match.group(1)


def _reset(client: TestClient, token: str, new_password: str):
    return client.post("/auth/reset-password", json={"token": token, "new_password": new_password})


def _can_log_in(client: TestClient, email: str, password: str) -> bool:
    return client.post("/auth/login", json={"email": email, "password": password}).status_code == 200


def _signed(claims: dict) -> str:
    """A reset token signed with the real key but with claims of the test's choosing."""
    now = datetime.datetime.now(datetime.UTC)
    payload = {
        **jwt_utils._base_claims(claims.pop("sub")),  # pylint: disable=protected-access
        "type": "reset",
        "exp": int((now + datetime.timedelta(minutes=30)).timestamp()),
        **claims,
    }
    return jwt.encode(
        payload,
        jwt_utils._private_key_str(),  # pylint: disable=protected-access
        algorithm=jwt_utils.ALGORITHM,
        headers=jwt_utils._token_headers(),  # pylint: disable=protected-access
    )


def test_a_reset_link_works_once(client: TestClient, sent_emails):
    _, email = _register(client)
    token = _reset_link_token(client, email, sent_emails)

    first = _reset(client, token, "NewPass!7")
    assert first.status_code == 200, first.text
    assert _can_log_in(client, email, "NewPass!7")

    again = _reset(client, token, "Hijack!8x")
    # Exactly the answer for a garbage token: nothing tells "used" from "invalid".
    assert again.status_code == 400 and again.json() == INVALID
    assert _reset(client, "not-a-token", "Hijack!8x").json() == INVALID
    assert _can_log_in(client, email, "NewPass!7")
    assert not _can_log_in(client, email, "Hijack!8x")


def test_using_a_newer_link_cancels_the_older_ones(client: TestClient, sent_emails):
    _, email = _register(client)
    older = _reset_link_token(client, email, sent_emails)
    newer = _reset_link_token(client, email, sent_emails)

    assert _reset(client, newer, "NewPass!7").status_code == 200
    stale = _reset(client, older, "Older!9xx")
    assert stale.status_code == 400 and stale.json() == INVALID
    assert _can_log_in(client, email, "NewPass!7")


def test_unused_links_still_work_until_the_password_changes(client: TestClient, sent_emails):
    """Two links asked for in a row are both valid (the second email can arrive first)."""
    _, email = _register(client)
    older = _reset_link_token(client, email, sent_emails)
    _reset_link_token(client, email, sent_emails)
    assert _reset(client, older, "NewPass!7").status_code == 200


def test_a_password_change_in_the_profile_cancels_open_links(client: TestClient, sent_emails):
    _, email = _register(client)
    token = _reset_link_token(client, email, sent_emails)
    access = client.post("/auth/login", json={"email": email, "password": PASSWORD}).json()["access_token"]
    changed = client.patch(
        "/users/me", headers={"Authorization": f"Bearer {access}"}, json={"password": "Changed!10", "current_password": PASSWORD}
    )
    assert changed.status_code == 200, changed.text

    response = _reset(client, token, "NewPass!7")
    assert response.status_code == 400 and response.json() == INVALID
    assert _can_log_in(client, email, "Changed!10")


def test_a_token_without_a_password_version_is_refused(client: TestClient, db_session):
    """Links sent before this check existed, or forged without the claim, never work."""
    user_id, email = _register(client)
    current = password_fingerprint(db_session.get(User, uuid.UUID(user_id)).password_hash)
    db_session.rollback()

    for claims in ({}, {"pwv": None}, {"pwv": ""}, {"pwv": 12345}, {"pwv": ("B" if current[0] == "A" else "A") + current[1:]}):
        token = _signed({"sub": user_id, "email": email, **claims})
        response = _reset(client, token, "NewPass!7")
        assert response.status_code == 400 and response.json() == INVALID, claims
    assert _can_log_in(client, email, PASSWORD)

    # The same hand-made token with the right fingerprint does work (the test token is sound).
    assert _reset(client, _signed({"sub": user_id, "email": email, "pwv": current}), "NewPass!7").status_code == 200


def test_an_account_without_a_password_hash_cannot_be_reset(client: TestClient, db_session, sent_emails):
    user_id, email = _register(client)
    user = db_session.get(User, uuid.UUID(user_id))
    user.password_hash = ""
    db_session.commit()

    token = _reset_link_token(client, email, sent_emails)  # still "sent", as for anyone
    assert jwt_utils.decode_token(token)["pwv"] is None
    for candidate in (token, _signed({"sub": user_id, "email": email, "pwv": password_fingerprint("")})):
        response = _reset(client, candidate, "NewPass!7")
        assert response.status_code == 400 and response.json() == INVALID
    db_session.expire_all()
    assert db_session.get(User, uuid.UUID(user_id)).password_hash == ""


def test_a_refused_reuse_is_audited(client: TestClient, db_session, sent_emails):
    user_id, email = _register(client)
    token = _reset_link_token(client, email, sent_emails)
    assert _reset(client, token, "NewPass!7").status_code == 200
    assert _reset(client, token, "Hijack!8x").status_code == 400

    reasons = [
        (e.details or {}).get("reason")
        for e in db_session.query(AuditEvent).filter(AuditEvent.principal_id == uuid.UUID(user_id)).all()
        if e.event_type == AuditEventType.AUTH_PASSWORD_RESET_FAILURE.value
    ]
    assert reasons == ["token_used_or_superseded"], reasons


def test_the_same_link_used_twice_at_once_resets_once(sent_emails, monkeypatch, test_settings):
    """Both requests would read the old password hash and pass without the row lock."""
    from app.auth import routes
    from app.main import app

    # Without `with`: a TestClient context runs the lifespan, whose shutdown disposes the pools.
    client = TestClient(app)
    _, email = _register(client)
    token = _reset_link_token(client, email, sent_emails)

    real_revoke = routes.revoke_refresh_tokens

    def slow_revoke(db, user_id) -> int:
        time.sleep(0.5)  # widen the window between the check and the commit
        return real_revoke(db, user_id)

    monkeypatch.setattr(routes, "revoke_refresh_tokens", slow_revoke)
    results: dict[str, int] = {}

    def reset(new_password: str) -> None:
        results[new_password] = _reset(TestClient(app), token, new_password).status_code

    threads = [threading.Thread(target=reset, args=(p,)) for p in ("Racer!One1", "Racer!Two2")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)

    assert sorted(results.values()) == [200, 400], results
    winner = next(p for p, code in results.items() if code == 200)
    loser = next(p for p, code in results.items() if code == 400)
    assert _can_log_in(client, email, winner) and not _can_log_in(client, email, loser)


def test_a_token_for_a_deleted_account_gets_the_same_answer(client: TestClient, db_session):
    user_id, email = _register(client)
    current = password_fingerprint(db_session.get(User, uuid.UUID(user_id)).password_hash)
    db_session.query(User).filter(User.id == uuid.UUID(user_id)).delete()
    db_session.commit()

    response = _reset(client, _signed({"sub": user_id, "email": email, "pwv": current}), "NewPass!7")
    assert response.status_code == 400 and response.json() == INVALID
    unknown = _reset(client, _signed({"sub": str(uuid.uuid4()), "email": email, "pwv": current}), "NewPass!7")
    assert unknown.status_code == 400 and unknown.json() == INVALID


# --- a password change ends every session (known issue #25) ---


def _login(client: TestClient, email: str, password: str = PASSWORD) -> dict:
    response = client.post("/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


def _refresh(client: TestClient, refresh_token: str):
    return client.post("/auth/refresh", json={"refresh_token": refresh_token})


def test_a_reset_revokes_every_refresh_token(client: TestClient, db_session, sent_emails):
    user_id, email = _register(client)
    sessions = [_login(client, email), _login(client, email)]
    token = _reset_link_token(client, email, sent_emails)

    assert _reset(client, token, "NewPass!7").status_code == 200
    for session in sessions:
        refused = _refresh(client, session["refresh_token"])
        assert refused.status_code == 401 and refused.json()["error"]["code"] == "unauthorized"
    live = db_session.query(RefreshToken).filter(
        RefreshToken.user_id == uuid.UUID(user_id), RefreshToken.revoked.is_(False)
    )
    assert live.count() == 0
    # A new login gets a working session again.
    assert _refresh(client, _login(client, email, "NewPass!7")["refresh_token"]).status_code == 200


def test_a_password_change_in_the_profile_revokes_every_refresh_token(client: TestClient):
    _, email = _register(client)
    other_device, this_one = _login(client, email), _login(client, email)
    changed = client.patch(
        "/users/me",
        headers={"Authorization": f"Bearer {this_one['access_token']}"},
        json={"password": "Changed!10", "current_password": PASSWORD},
    )
    assert changed.status_code == 200, changed.text

    for session in (other_device, this_one):
        assert _refresh(client, session["refresh_token"]).status_code == 401
    # Access tokens stay valid until they expire (documented).
    assert client.get("/users/me", headers={"Authorization": f"Bearer {this_one['access_token']}"}).status_code == 200
    assert _refresh(client, _login(client, email, "Changed!10")["refresh_token"]).status_code == 200


def test_a_profile_update_without_a_password_keeps_the_sessions(client: TestClient):
    _, email = _register(client)
    session = _login(client, email)
    renamed = client.patch(
        "/users/me", headers={"Authorization": f"Bearer {session['access_token']}"}, json={"display_name": "New"}
    )
    assert renamed.status_code == 200
    assert _refresh(client, session["refresh_token"]).status_code == 200


def test_a_profile_password_change_racing_a_reset_leaves_one_consistent_result(
    sent_emails, monkeypatch, test_settings
):
    """A reset and a profile password change at once end in one consistent password.

    Both take the user row lock, and check under it that the password is still the one they knew."""
    from app.auth import routes as auth_routes
    from app.main import app
    from app.users import routes as user_routes

    client = TestClient(app)
    _, email = _register(client)
    session = _login(client, email)
    token = _reset_link_token(client, email, sent_emails)

    real_revoke = auth_routes.revoke_refresh_tokens

    def slow_revoke(db, user_id) -> int:
        time.sleep(0.5)
        return real_revoke(db, user_id)

    monkeypatch.setattr(auth_routes, "revoke_refresh_tokens", slow_revoke)
    monkeypatch.setattr(user_routes, "revoke_refresh_tokens", slow_revoke)
    results: dict[str, int] = {}

    def reset() -> None:
        results["reset"] = _reset(TestClient(app), token, "NewPass!7").status_code

    def change() -> None:
        results["change"] = TestClient(app).patch(
            "/users/me",
            headers={"Authorization": f"Bearer {session['access_token']}"},
            json={"password": "Changed!10", "current_password": PASSWORD},
        ).status_code

    threads = [threading.Thread(target=reset), threading.Thread(target=change)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)

    # Whoever is second finds the password changed: the reset link or the current password is stale.
    assert (results["change"], results["reset"]) in ((200, 400), (403, 200)), results
    # Whatever the order, the last committed password is the one that works, and only one does.
    works = [p for p in ("NewPass!7", "Changed!10") if _can_log_in(client, email, p)]
    assert len(works) == 1, (results, works)
    assert works == (["Changed!10"] if results["change"] == 200 else ["NewPass!7"])


def test_a_link_stops_working_once_the_email_changed(client: TestClient, db_session, sent_emails):
    """Known issue #29: a link mailed to the old address is refused after an email change."""
    user_id, email = _register(client)
    token = _reset_link_token(client, email, sent_emails)
    user = db_session.get(User, uuid.UUID(user_id))
    user.email = f"moved_{uuid.uuid4().hex}@example.com"
    db_session.commit()

    response = _reset(client, token, "NewPass!7")
    assert response.status_code == 400 and response.json() == INVALID
    assert _can_log_in(client, user.email, PASSWORD)
    reasons = [
        (e.details or {}).get("reason")
        for e in db_session.query(AuditEvent).filter(AuditEvent.principal_id == uuid.UUID(user_id)).all()
        if e.event_type == AuditEventType.AUTH_PASSWORD_RESET_FAILURE.value
    ]
    assert reasons == ["email_changed"], reasons


def test_a_token_without_the_current_email_is_refused(client: TestClient, db_session):
    user_id, email = _register(client)
    current = password_fingerprint(db_session.get(User, uuid.UUID(user_id)).password_hash)
    db_session.rollback()
    for claims in ({}, {"email": None}, {"email": 123}, {"email": email.upper()}, {"email": "x" + email}):
        response = _reset(client, _signed({"sub": user_id, "pwv": current, **claims}), "NewPass!7")
        assert response.status_code == 400 and response.json() == INVALID, claims
    assert _can_log_in(client, email, PASSWORD)


def test_forgot_password_does_the_same_work_for_real_and_unknown_accounts(
    client: TestClient, sent_emails, monkeypatch
):
    """Known issue #28: no token signing or SMTP before the response, on either path; both
    write one audit event and queue the same task (which is a no-op for an unknown account)."""
    from fastapi import BackgroundTasks

    from app.auth import routes

    calls: list[tuple] = []
    queued: list[tuple] = []
    monkeypatch.setattr(BackgroundTasks, "add_task", lambda self, func, *args: queued.append((func, args)))
    monkeypatch.setattr(routes, "record_audit_event", lambda event, **kw: calls.append(("audit", event)))
    real_create = routes.create_reset_token
    monkeypatch.setattr(routes, "create_reset_token", lambda **kw: calls.append(("token",)) or real_create(**kw))

    _, email = _register(client)
    queued.clear()
    traces = []
    for address in (email, f"nobody_{uuid.uuid4().hex}@example.com"):
        calls.clear()
        response = client.post("/auth/forgot-password", json={"email": address})
        assert response.json() == {"message": "Reset link sent if email exists"}
        traces.append((list(calls), [func for func, _ in queued[-1:]]))
    task = routes._send_password_reset_email  # pylint: disable=protected-access
    assert traces[0] == traces[1] == ([("audit", AuditEventType.AUTH_PASSWORD_RESET_REQUEST)], [task])
    assert len(queued) == 2 and sent_emails == []

    for func, args in queued:  # after the response: only the real account gets a link
        func(*args)
    assert [to for to, _, _ in sent_emails] == [email]
