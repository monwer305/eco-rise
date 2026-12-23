"""Email verification (Phase 2): a link at registration; optional requirement at login."""

from __future__ import annotations

import re
import uuid

import pytest
from fastapi.testclient import TestClient

from app.enums import UserRole
from app.models import User
from app.utils.jwt import (
    create_access_token,
    create_email_verification_token,
    create_refresh_token,
    create_reset_token,
)

PASSWORD = "Passphrase!1"


def _register(client: TestClient) -> tuple[str, str]:
    email = f"verify_{uuid.uuid4().hex}@example.com"
    created = client.post("/auth/register", json={"email": email, "password": PASSWORD})
    assert created.status_code == 201, created.text
    return created.json()["id"], email


def _token_from(body: str) -> str:
    match = re.search(r"/verify-email\?token=([\w\-.]+)", body)
    assert match, body
    return match.group(1)


def _me(client: TestClient, email: str) -> dict:
    token = client.post("/auth/login", json={"email": email, "password": PASSWORD}).json()["access_token"]
    return client.get("/users/me", headers={"Authorization": f"Bearer {token}"}).json()


def test_registration_sends_a_link_that_verifies_the_email(client: TestClient, sent_emails, test_settings):
    user_id, email = _register(client)
    assert _me(client, email)["email_verified"] is False

    [(to, subject, body)] = sent_emails
    assert to == email and "Confirm" in subject
    assert f"{test_settings.APP_URL}/verify-email?token=" in body

    verified = client.post("/auth/verify-email", json={"token": _token_from(body)})
    assert verified.status_code == 200, verified.text
    assert verified.json()["id"] == user_id and verified.json()["email_verified"] is True
    assert _me(client, email)["email_verified"] is True

    # Following the link again is fine
    assert client.post("/auth/verify-email", json={"token": _token_from(body)}).status_code == 200


@pytest.mark.parametrize(
    "kind", ["garbage", "reset_token", "access_token", "refresh_token", "expired", "unknown_user"]
)
def test_bad_tokens_are_refused_alike(client: TestClient, kind):
    user_id, email = _register(client)
    token = {
        "garbage": "not-a-token",
        "reset_token": create_reset_token(user_id, email, password_hash="$2b$12$not-a-real-hash"),
        "access_token": create_access_token(subject=user_id, email=email, roles=[UserRole.USER]),
        "refresh_token": create_refresh_token(subject=user_id, email=email, roles=[UserRole.USER])["token"],
        "expired": create_email_verification_token(user_id, email, expires_hours=-1),
        "unknown_user": create_email_verification_token(str(uuid.uuid4()), email, 48),
    }[kind]
    response = client.post("/auth/verify-email", json={"token": token})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_verification_token"


def test_a_link_for_an_old_email_address_no_longer_works(client: TestClient, db_session, sent_emails):
    user_id, email = _register(client)
    token = _token_from(sent_emails[0][2])
    user = db_session.get(User, uuid.UUID(user_id))
    user.email = f"changed_{email}"
    db_session.commit()
    assert client.post("/auth/verify-email", json={"token": token}).status_code == 400


def test_resend_answers_the_same_and_only_emails_who_needs_it(client: TestClient, sent_emails):
    _, email = _register(client)
    client.post("/auth/verify-email", json={"token": _token_from(sent_emails[0][2])})
    _, unverified = _register(client)
    sent_emails.clear()

    replies = {
        client.post("/auth/verify-email/resend", json={"email": address}).json()["message"]
        for address in (email, unverified, "nobody@example.com")
    }
    assert len(replies) == 1  # same answer: nothing to learn about accounts
    assert [to for to, _, _ in sent_emails] == [unverified]


def test_resend_is_rate_limited(client: TestClient, monkeypatch, sent_emails):
    # The limiter needs Redis, which tests don't have: count calls instead, and check the wiring.
    calls: list[tuple[str, str]] = []

    def limiter(bucket, identifier, limit, window_seconds):  # noqa: ARG001
        calls.append((bucket, identifier))
        per_ip = [c for c in calls if c[0] == "verify-email"]
        return 600 if bucket == "verify-email" and len(per_ip) > 2 else None

    monkeypatch.setattr("app.auth.routes.check_rate_limit", limiter)
    _, email = _register(client)
    sent_emails.clear()
    responses = [client.post("/auth/verify-email/resend", json={"email": email}) for _ in range(3)]
    assert [r.status_code for r in responses] == [200, 200, 429]
    assert responses[2].headers["Retry-After"] == "600"
    assert {bucket for bucket, _ in calls} == {"verify-email", "verify-email-address"}
    assert ("verify-email-address", email) in calls  # per address alone, whatever the IP
    assert len(sent_emails) == 2  # the refused one sent nothing


def test_login_can_require_a_verified_email(client: TestClient, test_settings, monkeypatch, sent_emails):
    monkeypatch.setattr(test_settings, "REQUIRE_VERIFIED_EMAIL", True)
    _, email = _register(client)

    refused = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "email_not_verified"
    # A wrong password still gets the generic answer, not "not verified"
    assert client.post("/auth/login", json={"email": email, "password": "Wrong!pass1"}).status_code == 401

    client.post("/auth/verify-email", json={"token": _token_from(sent_emails[0][2])})
    assert client.post("/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200


def test_reset_links_point_at_the_app(client: TestClient, sent_emails, test_settings):
    _, email = _register(client)
    sent_emails.clear()
    client.post("/auth/forgot-password", json={"email": email})
    [(_, _, body)] = sent_emails
    assert f"{test_settings.APP_URL}/reset-password?token=" in body


def test_a_verification_token_does_not_log_anyone_in(client: TestClient, sent_emails):
    _, _ = _register(client)
    token = _token_from(sent_emails[0][2])
    assert client.get("/users/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_a_disabled_account_gets_the_generic_401_even_when_unverified(
    client: TestClient, test_settings, monkeypatch, db_session
):
    monkeypatch.setattr(test_settings, "REQUIRE_VERIFIED_EMAIL", True)
    user_id, email = _register(client)
    user = db_session.get(User, uuid.UUID(user_id))
    user.disabled = True
    db_session.commit()
    response = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 401


def test_resend_sends_nothing_to_a_disabled_account(client: TestClient, db_session, sent_emails):
    user_id, email = _register(client)
    user = db_session.get(User, uuid.UUID(user_id))
    user.disabled = True
    db_session.commit()
    sent_emails.clear()
    assert client.post("/auth/verify-email/resend", json={"email": email}).status_code == 200
    assert sent_emails == []


def test_the_super_admin_starts_verified(test_settings, db_session):
    from app.bootstrap import bootstrap

    bootstrap()
    admin = db_session.query(User).filter(User.email == test_settings.SUPER_ADMIN_EMAIL).one()
    assert admin.email_verified_at is not None
