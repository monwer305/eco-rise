from uuid import uuid4

from app.enums import UserRole
from app.utils.jwt import (
    build_jwks,
    create_access_token,
    create_refresh_token,
    create_reset_token,
    decode_token,
)
from app.utils.security import password_fingerprint, password_fingerprint_matches


def test_create_access_token_contains_claims():
    user_id = str(uuid4())
    token = create_access_token(
        subject=user_id, email="user@example.com", roles=[UserRole.USER]
    )
    payload = decode_token(token)
    assert payload["sub"] == user_id
    assert payload["email"] == "user@example.com"
    assert payload["roles"] == ["user"]
    assert payload["type"] == "access"


def test_create_refresh_token_returns_metadata():
    user_id = str(uuid4())
    info = create_refresh_token(
        subject=user_id, email="user@example.com", roles=[UserRole.USER]
    )
    payload = decode_token(info["token"])
    assert payload["type"] == "refresh"
    assert payload["jti"] == info["jti"]
    assert info["expires_at"] is not None


def test_create_reset_token_decodes():
    user_id = str(uuid4())
    token = create_reset_token(subject=user_id, email="reset@example.com", password_hash="$2b$12$abc")
    payload = decode_token(token)
    assert payload["type"] == "reset"
    assert payload["email"] == "reset@example.com"
    # A fingerprint of the hash (16 bytes, base64url), never the hash itself
    assert payload["pwv"] == password_fingerprint("$2b$12$abc")
    assert len(payload["pwv"]) == 22 and "abc" not in payload["pwv"]


def test_password_fingerprint_changes_with_the_hash_and_never_matches_nothing():
    assert password_fingerprint("$2b$12$abc") != password_fingerprint("$2b$12$abd")
    assert password_fingerprint(None) is None and password_fingerprint("") is None
    assert password_fingerprint_matches(password_fingerprint("h1"), "h1")
    assert not password_fingerprint_matches(password_fingerprint("h1"), "h2")
    assert not password_fingerprint_matches(None, "h1")
    assert not password_fingerprint_matches(123, "h1")
    assert not password_fingerprint_matches(password_fingerprint("h1"), None)
    assert not password_fingerprint_matches("", "")


def test_build_jwks_exposes_public_key_structure():
    jwks = build_jwks()
    assert "keys" in jwks and len(jwks["keys"]) == 1
    key = jwks["keys"][0]
    assert key["kty"] == "RSA"
    assert key["use"] == "sig"
    assert set(["n", "e"]).issubset(key.keys())
