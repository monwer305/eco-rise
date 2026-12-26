"""The password policy: published at GET /auth/password-policy, enforced with 400 weak_password."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.models import User
from app.utils.jwt import create_reset_token
from app.utils.security import WeakPassword, enforce_password_policy, unmet_password_rules

PASSWORD = "Passphrase!1"


def _register(client: TestClient, password: str = PASSWORD):
    return client.post("/auth/register", json={"email": f"pol_{uuid.uuid4().hex}@example.com", "password": password})


def test_the_policy_is_public_and_comes_from_the_settings(client: TestClient, test_settings, monkeypatch):
    response = client.get("/auth/password-policy")
    assert response.status_code == 200
    assert response.json() == {"min_length": 8, "max_bytes": 72, "requires": ["upper", "lower", "digit", "symbol"]}

    monkeypatch.setattr(test_settings, "PASSWORD_MIN_LENGTH", 12)
    monkeypatch.setattr(test_settings, "PASSWORD_REQUIRE_SYMBOL", False)
    monkeypatch.setattr(test_settings, "PASSWORD_REQUIRE_UPPER", False)
    assert client.get("/auth/password-policy").json() == {"min_length": 12, "max_bytes": 72, "requires": ["lower", "digit"]}


@pytest.mark.parametrize(
    "password, unmet",
    [
        ("Ab1!", ["min_length"]),
        ("abcdefgh", ["upper", "digit", "symbol"]),
        ("ABCDEFG1!", ["lower"]),
        ("Abcdefgh!", ["digit"]),
        ("Abcdefg12", ["symbol"]),
        ("Abcdefg 1", []),  # a space is a symbol
        ("Ébcdefg1!", []),  # Unicode letters count
        ("", ["min_length", "upper", "lower", "digit", "symbol"]),
        ("Aa1!" + "x" * 68, []),  # exactly 72 bytes
        ("Aa1!" + "x" * 69, ["max_bytes"]),
        ("Aa1!" + "é" * 35, ["max_bytes"]),  # 74 bytes in 39 characters
        ("Aa1!" + "x" * 5000, ["max_bytes"]),
    ],
)
def test_unmet_rules_are_exactly_what_the_policy_checks(password, unmet):
    assert unmet_password_rules(password) == unmet


def test_switched_off_rules_are_not_checked(test_settings, monkeypatch):
    monkeypatch.setattr(test_settings, "PASSWORD_REQUIRE_SYMBOL", False)
    monkeypatch.setattr(test_settings, "PASSWORD_REQUIRE_NUMBER", False)
    assert unmet_password_rules("Abcdefgh") == []


def test_the_error_lists_every_unmet_rule_in_words():
    with pytest.raises(WeakPassword) as raised:
        enforce_password_policy("abc")
    assert raised.value.unmet == ["min_length", "upper", "digit", "symbol"]
    assert str(raised.value) == (
        "The password needs at least 8 characters, an uppercase letter, a number, "
        "a symbol (anything but a letter or a number, a space too)."
    )


def _assert_weak(response, *words: str, password: str) -> None:
    assert response.status_code == 400, response.text
    error = response.json()["error"]
    assert error["code"] == "weak_password"
    for word in words:
        assert word in error["message"]
    assert password not in response.text


def test_register_refuses_a_weak_password_with_the_rules(client: TestClient, db_session):
    response = _register(client, "lowercase-only")
    _assert_weak(response, "an uppercase letter", "a number", password="lowercase-only")
    assert db_session.query(User).count() == 0


def test_reset_refuses_a_weak_password_with_the_rules(client: TestClient, db_session):
    created = _register(client).json()
    user = db_session.get(User, uuid.UUID(created["id"]))
    token = create_reset_token(created["id"], created["email"], user.password_hash)
    db_session.rollback()
    response = client.post("/auth/reset-password", json={"token": token, "new_password": "NOSYMBOL1"})
    _assert_weak(response, "a lowercase letter", "a symbol", password="NOSYMBOL1")
    # The link wasn't used up by the refusal.
    assert client.post("/auth/reset-password", json={"token": token, "new_password": "Better!Pass1"}).status_code == 200


def test_a_weak_password_with_a_bad_reset_token_says_nothing_about_the_token(client: TestClient):
    response = client.post("/auth/reset-password", json={"token": "not-a-token", "new_password": "weakweak"})
    assert response.json()["error"]["code"] == "weak_password"


def test_profile_password_change_refuses_a_weak_password_with_the_rules(client: TestClient):
    created = _register(client).json()
    access = client.post("/auth/login", json={"email": created["email"], "password": PASSWORD}).json()["access_token"]
    response = client.patch("/users/me", headers={"Authorization": f"Bearer {access}"}, json={"password": "Nodigits!!", "current_password": PASSWORD})
    _assert_weak(response, "a number", password="Nodigits!!")
    assert client.post("/auth/login", json={"email": created["email"], "password": PASSWORD}).status_code == 200


def test_other_auth_errors_stay_generic(client: TestClient):
    response = client.post("/auth/login", json={"email": "nobody@example.com", "password": "weak"})
    assert response.status_code == 401 and response.json()["error"]["code"] == "unauthorized"


def test_the_minimum_length_can_never_be_configured_below_8(test_settings):
    from pydantic import ValidationError

    from app.config_utils import Settings

    values = test_settings.model_dump()
    for bad in (7, 0, 73):
        with pytest.raises(ValidationError):
            Settings(**{**values, "PASSWORD_MIN_LENGTH": bad})
    assert Settings(**{**values, "PASSWORD_MIN_LENGTH": 12}).PASSWORD_MIN_LENGTH == 12


def test_a_short_password_is_weak_password_not_a_validation_error(client: TestClient):
    _assert_weak(_register(client, "Ab1!"), "at least 8 characters", password="Ab1!")


# --- sizes: never an unbounded value into bcrypt/passlib (#34) ---

HUGE = ("Aa1!" + "x" * 4996, "Aa1!" + "x" * 99_996)  # 5000 and 100k characters


@pytest.mark.parametrize("password", HUGE + ("Aa1!" + "x" * 69,))
def test_too_long_new_passwords_are_weak_password_everywhere(client: TestClient, db_session, password):
    _assert_weak(_register(client, password), "at most 72 bytes", password=password)

    created = _register(client).json()
    user = db_session.get(User, uuid.UUID(created["id"]))
    token = create_reset_token(created["id"], created["email"], user.password_hash)
    db_session.rollback()
    _assert_weak(
        client.post("/auth/reset-password", json={"token": token, "new_password": password}),
        "at most 72 bytes",
        password=password,
    )
    access = client.post("/auth/login", json={"email": created["email"], "password": PASSWORD}).json()["access_token"]
    _assert_weak(
        client.patch("/users/me", headers={"Authorization": f"Bearer {access}"}, json={"password": password, "current_password": "x"}),
        "at most 72 bytes",
        password=password,
    )


@pytest.mark.parametrize("password", HUGE)
def test_a_huge_password_at_login_or_deletion_is_the_usual_answer(client: TestClient, password):
    created = _register(client).json()
    login = client.post("/auth/login", json={"email": created["email"], "password": password})
    assert login.status_code == 401 and login.json()["error"]["message"] == "Authentication failed"
    unknown = client.post("/auth/login", json={"email": "nobody@example.com", "password": password})
    assert unknown.status_code == 401

    access = client.post("/auth/login", json={"email": created["email"], "password": PASSWORD}).json()["access_token"]
    deletion = client.request("DELETE", "/users/me", headers={"Authorization": f"Bearer {access}"}, json={"password": password})
    assert deletion.status_code == 422  # over the confirmation's 1024 characters: nothing hashed


def test_verify_never_passes_an_unbounded_value_to_passlib(monkeypatch):
    from app.utils import security

    calls: list[int] = []
    monkeypatch.setattr(security.pwd_ctx, "verify", lambda plain, hashed: calls.append(len(plain)) or False)
    assert not security.verify_password("x" * 5000, "$2b$12$whatever")
    assert calls == []
    with pytest.raises(ValueError):
        security.hash_password("Aa1!" + "x" * 69)


def test_an_existing_long_password_still_logs_in(client: TestClient, db_session):
    """Set before the limit (bcrypt kept 72 bytes of it): logging in with it keeps working."""
    from app.utils.security import pwd_ctx

    created = _register(client).json()
    long_password = "Aa1!" + "y" * 200
    user = db_session.get(User, uuid.UUID(created["id"]))
    user.password_hash = pwd_ctx.hash(long_password)
    db_session.commit()
    assert client.post("/auth/login", json={"email": created["email"], "password": long_password}).status_code == 200
