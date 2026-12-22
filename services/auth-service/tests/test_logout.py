"""POST /auth/logout and /auth/logout-all: revoking refresh tokens."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.models import RefreshToken
from app.utils.jwt import create_access_token, create_refresh_token

PASSWORD = "Passphrase!1"


def _login(client: TestClient) -> dict[str, str]:
    email = f"user_{uuid.uuid4().hex}@example.com"
    assert client.post("/auth/register", json={"email": email, "password": PASSWORD}).status_code == 201
    resp = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert resp.status_code == 200
    return resp.json()


def _refresh(client: TestClient, token: str) -> int:
    return client.post("/auth/refresh", json={"refresh_token": token}).status_code


def test_logout_revokes_exactly_that_token(client: TestClient):
    first = _login(client)
    # Same account, a second device.
    email = client.get("/auth/verify", headers={"Authorization": f"Bearer {first['access_token']}"}).json()["email"]
    second = client.post("/auth/login", json={"email": email, "password": PASSWORD}).json()

    resp = client.post("/auth/logout", json={"refresh_token": first["refresh_token"]})

    assert resp.status_code == 204
    assert resp.content == b""
    assert _refresh(client, first["refresh_token"]) == 401
    assert _refresh(client, second["refresh_token"]) == 200


def test_logout_is_idempotent(client: TestClient):
    tokens = _login(client)
    assert client.post("/auth/logout", json={"refresh_token": tokens["refresh_token"]}).status_code == 204
    assert client.post("/auth/logout", json={"refresh_token": tokens["refresh_token"]}).status_code == 204


def test_logout_with_unknown_or_invalid_token_is_204_too(client: TestClient):
    unknown = create_refresh_token(subject=str(uuid.uuid4()), email="ghost@example.com", roles=[])["token"]
    access = create_access_token(subject=str(uuid.uuid4()), email="ghost@example.com", roles=[])

    for token in (unknown, access, "not-a-jwt", ""):
        resp = client.post("/auth/logout", json={"refresh_token": token})
        assert resp.status_code == 204, token
        assert resp.content == b""


def test_logout_with_an_access_token_revokes_nothing(client: TestClient):
    tokens = _login(client)
    assert client.post("/auth/logout", json={"refresh_token": tokens["access_token"]}).status_code == 204
    assert _refresh(client, tokens["refresh_token"]) == 200


def test_logout_needs_the_token_field(client: TestClient):
    assert client.post("/auth/logout", json={}).status_code == 422


def test_logout_all_revokes_every_token_of_the_user_only(client: TestClient, db_session):
    mine = _login(client)
    email = client.get("/auth/verify", headers={"Authorization": f"Bearer {mine['access_token']}"}).json()["email"]
    mine_too = client.post("/auth/login", json={"email": email, "password": PASSWORD}).json()
    theirs = _login(client)

    resp = client.post("/auth/logout-all", headers={"Authorization": f"Bearer {mine['access_token']}"})

    assert resp.status_code == 204
    assert _refresh(client, mine["refresh_token"]) == 401
    assert _refresh(client, mine_too["refresh_token"]) == 401
    assert _refresh(client, theirs["refresh_token"]) == 200
    # The access token itself stays valid until it expires (documented).
    assert client.get("/auth/verify", headers={"Authorization": f"Bearer {mine['access_token']}"}).status_code == 200
    assert db_session.query(RefreshToken).filter(RefreshToken.revoked.is_(False)).count() == 1


def test_logout_all_requires_an_access_token(client: TestClient):
    tokens = _login(client)

    assert client.post("/auth/logout-all").status_code in (401, 403)
    as_refresh = client.post("/auth/logout-all", headers={"Authorization": f"Bearer {tokens['refresh_token']}"})
    assert as_refresh.status_code == 401
    assert _refresh(client, tokens["refresh_token"]) == 200
