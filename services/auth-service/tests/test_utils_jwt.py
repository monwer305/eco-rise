from uuid import uuid4

from app.enums import UserRole
from app.utils.jwt import (
    build_jwks,
    create_access_token,
    create_refresh_token,
    create_reset_token,
    decode_token,
)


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
    token = create_reset_token(subject=user_id, email="reset@example.com")
    payload = decode_token(token)
    assert payload["type"] == "reset"
    assert payload["email"] == "reset@example.com"


def test_build_jwks_exposes_public_key_structure():
    jwks = build_jwks()
    assert "keys" in jwks and len(jwks["keys"]) == 1
    key = jwks["keys"][0]
    assert key["kty"] == "RSA"
    assert key["use"] == "sig"
    assert set(["n", "e"]).issubset(key.keys())
