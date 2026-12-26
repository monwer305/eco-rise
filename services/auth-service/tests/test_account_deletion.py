"""Account deletion and data export (Phase 2, ADR 0007)."""

from __future__ import annotations

import uuid
from datetime import timedelta
from uuid import UUID

import httpx
from fastapi.testclient import TestClient

from app.models import AccountDeletion, AuditEvent, RefreshToken, User, utcnow
from app.services import account_deletion

PASSWORD = "Passphrase!1"


def _user(client: TestClient, name: str = "Mira") -> tuple[str, str, dict, str]:
    email = f"del_{uuid.uuid4().hex}@example.com"
    created = client.post("/auth/register", json={"email": email, "password": PASSWORD, "display_name": name})
    assert created.status_code == 201, created.text
    tokens = client.post("/auth/login", json={"email": email, "password": PASSWORD}).json()
    return created.json()["id"], email, {"Authorization": f"Bearer {tokens['access_token']}"}, tokens["refresh_token"]


def _delete(client: TestClient, auth: dict, password: str = PASSWORD):
    return client.request("DELETE", "/users/me", headers=auth, json={"password": password})


def _ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(204)


# --- deletion ---


def test_wrong_password_is_the_generic_401_and_deletes_nothing(client: TestClient, db_session):
    user_id, _, auth, _ = _user(client)
    response = _delete(client, auth, "Wrong-password!1")
    assert response.status_code == 401
    assert response.json() == {"error": {"code": "unauthorized", "message": "Authentication failed"}}
    assert db_session.get(User, uuid.UUID(user_id)) is not None
    assert db_session.query(AccountDeletion).count() == 0
    assert client.get("/users/me", headers=auth).status_code == 200


def test_deletion_is_rate_limited(client: TestClient, db_session, monkeypatch):
    # Only the wiring (bucket, identifier, limit); the limiter has its own tests.
    calls: list[tuple[str, str]] = []

    def limiter(bucket, identifier, limit, window_seconds):  # noqa: ARG001
        calls.append((bucket, identifier))
        return 120 if len(calls) > 2 else None

    monkeypatch.setattr("app.users.routes.check_rate_limit", limiter)
    user_id, _, auth, _ = _user(client)
    statuses = [_delete(client, auth, "Wrong-password!1").status_code for _ in range(3)]
    assert statuses == [401, 401, 429]
    refused = _delete(client, auth)  # even with the right password, until the window passes
    assert refused.status_code == 429 and refused.headers["Retry-After"] == "120"
    assert refused.json()["error"]["code"] == "rate_limited"
    assert calls[0] == ("confirm_password", user_id)  # per account
    assert db_session.get(User, uuid.UUID(user_id)) is not None


def test_deletion_needs_a_login_and_a_password(client: TestClient):
    _, _, auth, _ = _user(client)
    assert client.request("DELETE", "/users/me", json={"password": PASSWORD}).status_code in (401, 403)
    assert client.request("DELETE", "/users/me", headers=auth, json={}).status_code == 422


def test_deleting_the_account_removes_it_at_once(client: TestClient, db_session, downstream_services):
    user_id, email, auth, refresh = _user(client)

    response = _delete(client, auth)
    assert response.status_code == 202, response.text
    assert "deleted" in response.json()["message"]

    uid = uuid.UUID(user_id)
    assert db_session.get(User, uid) is None
    assert db_session.query(RefreshToken).filter(RefreshToken.user_id == uid).count() == 0
    # Everything that checks the token here stops working at once.
    assert client.get("/users/me", headers=auth).status_code == 401
    assert client.get("/auth/verify", headers=auth).status_code == 401
    assert client.post("/auth/login", json={"email": email, "password": PASSWORD}).status_code == 401
    assert client.post("/auth/refresh", json={"refresh_token": refresh}).status_code == 401
    # The other services were unreachable (the default in tests): the deletion waits in the outbox.
    deletion = db_session.get(AccountDeletion, uid)
    assert deletion is not None and deletion.attempts == 1 and deletion.activity_done_at is None
    assert "ConnectError" in deletion.last_error
    # The same address can sign up again, as a new person.
    again = client.post("/auth/register", json={"email": email, "password": PASSWORD})
    assert again.status_code == 201 and again.json()["id"] != user_id


def test_audit_events_are_kept_but_anonymised(client: TestClient, db_session):
    user_id, email, auth, _ = _user(client)
    client.post("/auth/login", json={"email": email, "password": "Wrong-password!1"}, headers={"user-agent": "ua/1"})
    other_id, other_email, _, _ = _user(client)
    client.post("/auth/login", json={"email": other_email, "password": "Wrong-password!1"})
    before = db_session.query(AuditEvent).count()
    assert before == 2

    assert _delete(client, auth).status_code == 202

    db_session.expire_all()
    events = db_session.query(AuditEvent).all()
    assert len(events) == before  # still countable
    mine = [e for e in events if e.principal_id is None]
    assert len(mine) == 1
    assert (mine[0].principal_email, mine[0].ip_address, mine[0].user_agent) == (None, None, None)
    assert mine[0].event_type == "auth.login.failure"
    # Other people's events are untouched.
    others = [e for e in events if e.principal_id is not None]
    assert [(str(e.principal_id), e.principal_email) for e in others] == [(other_id, other_email)]
    assert user_id not in {str(e.principal_id) for e in events}


def test_deletion_is_finished_right_away_when_both_services_answer(client: TestClient, db_session, downstream_services):
    downstream_services.handler = _ok
    user_id, _, auth, _ = _user(client)

    assert _delete(client, auth).status_code == 202

    assert db_session.query(AccountDeletion).count() == 0
    calls = [(r.method, str(r.url), r.headers.get("X-Internal-Secret")) for r in downstream_services.requests]
    assert calls == [
        ("DELETE", f"http://activity.test/internal/users/{user_id}", "test-internal-secret"),
        ("DELETE", f"http://leaderboard.test/internal/users/{user_id}", "test-internal-secret"),
    ]


# --- the worker ---


def _queue(db_session, **fields) -> AccountDeletion:
    deletion = AccountDeletion(user_id=uuid.uuid4(), **fields)
    db_session.add(deletion)
    db_session.commit()
    return deletion


def _run(db_session, downstream_services) -> int:
    with account_deletion._http_client() as http:
        finished = account_deletion.process_due_deletions(db_session, http)
    db_session.commit()
    return finished


def test_worker_retries_with_a_growing_delay_and_keeps_finished_steps(db_session, downstream_services):
    deletion = _queue(db_session)
    user_id = deletion.user_id

    # Leaderboard down: activity's part is done and remembered, the rest waits.
    downstream_services.handler = lambda r: httpx.Response(503 if "leaderboard" in r.url.host else 204)
    assert _run(db_session, downstream_services) == 0
    db_session.expire_all()
    row = db_session.get(AccountDeletion, user_id)
    assert row.attempts == 1 and row.activity_done_at is not None and row.leaderboard_done_at is None
    assert row.last_error == "StepFailed: leaderboard service answered 503"
    first_delay = row.next_attempt_at - utcnow()
    assert timedelta(seconds=5) < first_delay <= timedelta(seconds=10)

    # Not due yet: nothing is sent.
    downstream_services.requests.clear()
    assert _run(db_session, downstream_services) == 0
    assert downstream_services.requests == []

    # Due again, still failing: the delay doubles.
    row.next_attempt_at = utcnow() - timedelta(seconds=1)
    db_session.commit()
    _run(db_session, downstream_services)
    db_session.expire_all()
    row = db_session.get(AccountDeletion, user_id)
    assert row.attempts == 2
    assert timedelta(seconds=15) < row.next_attempt_at - utcnow() <= timedelta(seconds=20)
    # Activity isn't asked again once it has done its part.
    assert [r.url.host for r in downstream_services.requests] == ["leaderboard.test"]

    # Back up: finished, and the row is gone.
    row.next_attempt_at = utcnow() - timedelta(seconds=1)
    db_session.commit()
    downstream_services.handler = _ok
    downstream_services.requests.clear()
    assert _run(db_session, downstream_services) == 1
    assert db_session.get(AccountDeletion, user_id) is None
    assert [r.url.host for r in downstream_services.requests] == ["leaderboard.test"]


def test_leaderboard_is_asked_only_after_activity(db_session, downstream_services):
    """Activity first: no award still in its outbox can reach the leaderboard afterwards."""
    _queue(db_session)
    downstream_services.handler = lambda r: httpx.Response(500 if "activity" in r.url.host else 204)
    assert _run(db_session, downstream_services) == 0
    assert [r.url.host for r in downstream_services.requests] == ["activity.test"]


def test_a_refused_secret_is_a_failure_too(db_session, downstream_services):
    deletion = _queue(db_session)
    downstream_services.handler = lambda r: httpx.Response(401)
    assert _run(db_session, downstream_services) == 0
    db_session.expire_all()
    assert db_session.get(AccountDeletion, deletion.user_id).attempts == 1


def test_retry_delay_is_capped(test_settings):
    assert account_deletion._retry_delay(1) == 10
    assert account_deletion._retry_delay(2) == 20
    assert account_deletion._retry_delay(30) == test_settings.ACCOUNT_DELETION_RETRY_MAX_SECONDS
    # Never overflows, however long a service has been refusing.
    assert account_deletion._retry_delay(5000) == test_settings.ACCOUNT_DELETION_RETRY_MAX_SECONDS


def test_one_rows_failure_never_undoes_or_blocks_another(db_session, downstream_services, monkeypatch):
    first = _queue(db_session, next_attempt_at=utcnow() - timedelta(minutes=2))
    second = _queue(db_session, next_attempt_at=utcnow() - timedelta(minutes=1))
    third = _queue(db_session, attempts=5000)  # a long-refusing one doesn't overflow the backoff
    first_id, second_id, third_id = first.user_id, second.user_id, third.user_id
    downstream_services.handler = lambda r: httpx.Response(503)
    real = account_deletion._record_failure
    calls: list[UUID] = []

    def flaky(deletion, exc, now):
        calls.append(deletion.user_id)
        if len(calls) == 1:
            raise RuntimeError("database hiccup")  # saving the first row's failure fails
        real(deletion, exc, now)

    monkeypatch.setattr(account_deletion, "_record_failure", flaky)
    assert _run(db_session, downstream_services) == 0
    assert calls == [first_id, second_id, third_id]  # each row once, the others still worked on
    db_session.expire_all()
    assert db_session.get(AccountDeletion, first_id).attempts == 0  # only its own change undone
    assert db_session.get(AccountDeletion, second_id).attempts == 1
    assert db_session.get(AccountDeletion, third_id).attempts == 5001


def test_rows_are_committed_one_by_one(db_session, downstream_services):
    """A later row's trouble can't take back an earlier row's finished steps."""
    done, failing = _queue(db_session), _queue(db_session)
    done_id, failing_id = done.user_id, failing.user_id

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(204 if str(done_id) in str(request.url) else 503)

    downstream_services.handler = handler
    assert _run(db_session, downstream_services) == 1
    db_session.expire_all()
    assert db_session.get(AccountDeletion, done_id) is None
    assert db_session.get(AccountDeletion, failing_id).attempts == 1


def test_missing_service_url_keeps_the_deletion_waiting(db_session, downstream_services, test_settings, monkeypatch):
    monkeypatch.setattr(test_settings, "ACTIVITY_SERVICE_URL", None)
    deletion = _queue(db_session)
    downstream_services.handler = _ok
    assert _run(db_session, downstream_services) == 0
    assert downstream_services.requests == []
    db_session.expire_all()
    assert "not configured" in db_session.get(AccountDeletion, deletion.user_id).last_error


def test_run_once_works_off_the_outbox_and_sets_the_gauges(db_session, downstream_services):
    _queue(db_session, requested_at=utcnow() - timedelta(hours=2))
    account_deletion.run_once()  # unreachable services
    assert account_deletion.PENDING._value.get() == 1
    assert account_deletion.OLDEST_AGE._value.get() >= 7200

    db_session.query(AccountDeletion).update({AccountDeletion.next_attempt_at: utcnow()})
    db_session.commit()
    downstream_services.handler = _ok
    assert account_deletion.run_once() == 1
    assert account_deletion.PENDING._value.get() == 0
    assert account_deletion.OLDEST_AGE._value.get() == 0


# --- export ---


def test_export_has_the_profile_and_own_audit_events_only(client: TestClient):
    user_id, email, auth, _ = _user(client, "Ana")
    client.post("/auth/login", json={"email": email, "password": "Wrong-password!1"})
    _, other_email, _, _ = _user(client)
    client.post("/auth/login", json={"email": other_email, "password": "Wrong-password!1"})

    response = client.get("/users/me/export", headers=auth)
    assert response.status_code == 200, response.text
    body = response.json()
    assert {k: body[k] for k in ("id", "email", "display_name", "visibility", "role", "email_verified")} == {
        "id": user_id,
        "email": email,
        "display_name": "Ana",
        "visibility": "anonymous",
        "role": "user",
        "email_verified": False,
    }
    assert body["created_at"] and body["updated_at"]
    assert [e["event_type"] for e in body["audit_events"]] == ["auth.login.failure"]
    assert body["audit_events"][0]["details"] == {"reason": "invalid_credentials"}
    text = response.text
    assert other_email not in text
    for secret in ("password", "hash", "token", "jti"):
        assert secret not in text


def test_export_leaves_out_events_for_the_address_before_the_account_existed(client: TestClient):
    email = f"early_{uuid.uuid4().hex}@example.com"
    # Someone tries the address before anyone has registered it: their IP is not this person's.
    client.post("/auth/login", json={"email": email, "password": "Wrong-password!1"}, headers={"user-agent": "stranger/1"})
    client.post("/auth/forgot-password", json={"email": email})
    assert client.post("/auth/register", json={"email": email, "password": PASSWORD}).status_code == 201
    token = client.post("/auth/login", json={"email": email, "password": PASSWORD}).json()["access_token"]

    response = client.get("/users/me/export", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["audit_events"] == []
    assert "stranger" not in response.text


def test_export_needs_a_login(client: TestClient):
    assert client.get("/users/me/export").status_code in (401, 403)
    assert client.get("/users/me/export", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_concurrent_deletions_of_one_account_never_fail(db_session, monkeypatch):
    """QA: 4 identical DELETE /users/me at once gave one 202 and three 500s (UniqueViolation)."""
    import threading
    import time

    from app.main import app
    from app.users import routes

    user_id, _, auth, _ = _user(TestClient(app))
    real = routes.ensure_not_last_super_admin

    def slow_check(db, uid):
        real(db, uid)
        time.sleep(0.5)  # every request has checked the password before any commits

    monkeypatch.setattr(routes, "ensure_not_last_super_admin", slow_check)
    statuses: list[int] = [0] * 4

    def run(index: int) -> None:
        # Without `with`: a TestClient context runs the lifespan, whose shutdown disposes the pools.
        statuses[index] = _delete(TestClient(app, raise_server_exceptions=False), auth).status_code

    threads = [threading.Thread(target=run, args=(i,)) for i in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    # The first wins; the others find the account gone: the generic 401, never a 500.
    assert sorted(statuses) == [202, 401, 401, 401], statuses
    deletions = db_session.query(AccountDeletion).all()
    assert [str(d.user_id) for d in deletions] == [user_id]
    assert {s.step for s in deletions[0].steps} == set(account_deletion.STEPS)
