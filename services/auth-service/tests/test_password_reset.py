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
from app.models import AuditEvent, User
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
        "/users/me", headers={"Authorization": f"Bearer {access}"}, json={"password": "Changed!10"}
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

    real_hash = routes.hash_password

    def slow_hash(password: str) -> str:
        time.sleep(0.3)  # widen the window between the check and the commit
        return real_hash(password)

    monkeypatch.setattr(routes, "hash_password", slow_hash)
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
