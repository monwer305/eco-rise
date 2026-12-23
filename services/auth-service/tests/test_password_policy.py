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
    assert response.json() == {"min_length": 8, "requires": ["upper", "lower", "digit", "symbol"]}

    monkeypatch.setattr(test_settings, "PASSWORD_MIN_LENGTH", 12)
    monkeypatch.setattr(test_settings, "PASSWORD_REQUIRE_SYMBOL", False)
    monkeypatch.setattr(test_settings, "PASSWORD_REQUIRE_UPPER", False)
    assert client.get("/auth/password-policy").json() == {"min_length": 12, "requires": ["lower", "digit"]}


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
    response = client.patch("/users/me", headers={"Authorization": f"Bearer {access}"}, json={"password": "Nodigits!!"})
    _assert_weak(response, "a number", password="Nodigits!!")
    assert client.post("/auth/login", json={"email": created["email"], "password": PASSWORD}).status_code == 200


def test_other_auth_errors_stay_generic(client: TestClient):
    response = client.post("/auth/login", json={"email": "nobody@example.com", "password": "weak"})
    assert response.status_code == 401 and response.json()["error"]["code"] == "unauthorized"
