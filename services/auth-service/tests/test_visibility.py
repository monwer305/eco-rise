"""Privacy settings (Phase 1): anonymous by default; public people may be named to others."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.config_utils import ConfigMapper

SECRET = "visibility-test-secret"


@pytest.fixture(autouse=True)
def internal_secret(test_settings, monkeypatch):
    monkeypatch.setattr(test_settings, "INTERNAL_SECRET", SECRET)
    assert ConfigMapper.get().INTERNAL_SECRET == SECRET


def _user(client: TestClient, name: str | None = "Tester") -> tuple[str, dict]:
    email = f"vis_{uuid.uuid4().hex}@example.com"
    body = {"email": email, "password": "Passphrase!1"}
    if name is not None:
        body["display_name"] = name
    created = client.post("/auth/register", json=body)
    assert created.status_code == 201, created.text
    token = client.post("/auth/login", json={"email": email, "password": "Passphrase!1"}).json()["access_token"]
    return created.json()["id"], {"Authorization": f"Bearer {token}"}


def _profiles(client: TestClient, ids: list[str], secret: str | None = SECRET):
    headers = {"X-Internal-Secret": secret} if secret is not None else {}
    return client.get("/internal/users/profiles", params=[("ids", i) for i in ids], headers=headers)


def test_everyone_starts_anonymous(client: TestClient):
    user_id, auth = _user(client)
    assert client.get("/users/me", headers=auth).json()["visibility"] == "anonymous"
    assert _profiles(client, [user_id]).json() == {"items": []}


def test_choosing_public_and_back(client: TestClient):
    user_id, auth = _user(client, "Mira")
    assert client.patch("/users/me", headers=auth, json={"visibility": "public"}).status_code == 200
    assert client.get("/users/me", headers=auth).json()["visibility"] == "public"
    assert _profiles(client, [user_id]).json() == {"items": [{"id": user_id, "display_name": "Mira", "avatar_url": None}]}

    client.patch("/users/me", headers=auth, json={"visibility": "anonymous"})
    assert _profiles(client, [user_id]).json() == {"items": []}


def test_only_public_people_are_returned(client: TestClient):
    public_id, public_auth = _user(client, "Ana")
    anon_id, _ = _user(client, "Ben")
    nameless_id, nameless_auth = _user(client, None)
    client.patch("/users/me", headers=public_auth, json={"visibility": "public"})
    client.patch("/users/me", headers=nameless_auth, json={"visibility": "public"})

    items = _profiles(client, [public_id, anon_id, nameless_id, str(uuid.uuid4())]).json()["items"]
    assert sorted((i["id"], i["display_name"]) for i in items) == sorted(
        [(public_id, "Ana"), (nameless_id, None)]
    )


def test_unknown_visibility_and_long_names_are_rejected(client: TestClient):
    _, auth = _user(client)
    assert client.patch("/users/me", headers=auth, json={"visibility": "friends"}).status_code == 422
    assert client.patch("/users/me", headers=auth, json={"display_name": "x" * 81}).status_code == 422


def test_profiles_need_the_internal_secret(client: TestClient, test_settings, monkeypatch):
    user_id, _ = _user(client)
    assert _profiles(client, [user_id], secret=None).status_code == 401
    assert _profiles(client, [user_id], secret="wrong").status_code == 401
    monkeypatch.setattr(test_settings, "INTERNAL_SECRET", "")  # unset: refused, never open
    assert _profiles(client, [user_id], secret="").status_code == 401


def test_profiles_limit_how_many_ids(client: TestClient):
    assert _profiles(client, [str(uuid.uuid4()) for _ in range(201)]).status_code == 422
    assert _profiles(client, []).status_code == 422
