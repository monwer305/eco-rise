"""Only access tokens log someone in; reset, refresh and verification tokens are refused."""

from __future__ import annotations

import time
import uuid

import pytest
import rsa
from fastapi.testclient import TestClient
from jose import jwt

from app.core import security

_PUBLIC_KEY, _PRIVATE_KEY = rsa.newkeys(2048)
_PRIVATE = _PRIVATE_KEY.save_pkcs1().decode()
_PUBLIC = _PUBLIC_KEY.save_pkcs1().decode()


@pytest.fixture(autouse=True)
def signing_key(monkeypatch):
    monkeypatch.setattr(security, "_load_public_key", lambda: _PUBLIC)


def _token(token_type: str | None) -> str:
    claims = {"sub": str(uuid.uuid4()), "roles": ["user"], "exp": int(time.time()) + 600}
    if token_type is not None:
        claims["type"] = token_type
    return jwt.encode(claims, _PRIVATE, algorithm="RS256")


def _me(client: TestClient, token: str) -> int:
    return client.get("/leaderboard/me", headers={"Authorization": f"Bearer {token}"}).status_code


def test_an_access_token_works(client: TestClient) -> None:
    assert _me(client, _token("access")) == 200


@pytest.mark.parametrize("token_type", ["refresh", "reset", "verify_email", None])
def test_other_tokens_are_refused(client: TestClient, token_type) -> None:
    assert _me(client, _token(token_type)) == 401


def test_optional_token_routes_refuse_them_too(client: TestClient) -> None:
    url = f"/community/activities/{uuid.uuid4()}"
    headers = {"Authorization": f"Bearer {_token('verify_email')}"}
    assert client.get(url, headers=headers).status_code == 401
    assert client.get(url, headers={"Authorization": f"Bearer {_token('access')}"}).status_code == 200
