import pytest

from app.utils.security import (
    enforce_password_policy,
    hash_password,
    hash_token,
    verify_password,
)


@pytest.mark.parametrize(
    "password",
    [
        "ValidPass!1",
        "Another#Password2",
    ],
)
def test_enforce_password_policy_accepts_strong_password(password):
    enforce_password_policy(password)


@pytest.mark.parametrize(
    "password",
    [
        "short1!",
        "alllowercase1!",
        "ALLUPPERCASE1!",
        "NoSymbol123",
        "NoNumbers!!!",
    ],
)
def test_enforce_password_policy_rejects_weak_passwords(password):
    with pytest.raises(ValueError):
        enforce_password_policy(password)


def test_hash_and_verify_password_roundtrip():
    raw = "RoundTrip!3"
    hashed = hash_password(raw)
    assert hashed != raw
    assert verify_password(raw, hashed)
    assert not verify_password("Wrong!4", hashed)


def test_hash_token_is_deterministic_and_unique():
    token = "refresh-token"
    other = "other-token"
    assert hash_token(token) == hash_token(token)
    assert hash_token(token) != hash_token(other)
