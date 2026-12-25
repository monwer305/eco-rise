"""Privacy settings (Phase 1): anonymous by default; public people may be named to others."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.config_utils import ConfigMapper
from app.models import User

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


BAD_NAMES = ["A\u202enn", "A\u200bnn", "A\nnn", "A\x00nn", "\u3164", "\u200d", "\u0301"]


@pytest.mark.parametrize("name", BAD_NAMES)
def test_names_others_couldnt_read_are_refused(client: TestClient, name):
    body = {"email": f"vis_{uuid.uuid4().hex}@example.com", "password": "Passphrase!1", "display_name": name}
    _, auth = _user(client)
    for refused in (client.post("/auth/register", json=body), client.patch("/users/me", headers=auth, json={"display_name": name})):
        assert refused.status_code == 422 and refused.json()["error"]["code"] == "validation_error"
        assert "body.display_name" in refused.text
    assert client.get("/users/me", headers=auth).json()["display_name"] == "Tester"


@pytest.mark.parametrize("name", [
    "\u0639\u0644\u06cc\u200c\u0631\u0636\u0627", "\u0dc1\u0dca\u200d\u0dbb\u0dd3", "\U0001f468\u200d\U0001f469\u200d\U0001f467", "x" * 80,
])
def test_names_in_any_script_are_kept(client: TestClient, name):
    _, auth = _user(client, f"  {name} ")
    assert client.get("/users/me", headers=auth).json()["display_name"] == name
    for sent, kept in (("", None), (f" {name}\n", name)):
        assert client.patch("/users/me", headers=auth, json={"display_name": sent}).status_code == 200
        assert client.get("/users/me", headers=auth).json()["display_name"] == kept


def test_registering_takes_the_names_it_always_did(client: TestClient):
    """Up to the column's length, and none at all; one more was a server error."""
    for name, kept in (("x" * 255, "x" * 255), ("", None), ("  ", None)):
        assert client.get("/users/me", headers=_user(client, name)[1]).json()["display_name"] == kept
    body = {"email": f"vis_{uuid.uuid4().hex}@example.com", "password": "Passphrase!1", "display_name": "x" * 256}
    assert client.post("/auth/register", json=body).status_code == 422


@pytest.mark.parametrize("name", ["A\u202enn", "\u3164", "x" * 200])
def test_an_account_with_an_older_name_goes_on_working(client: TestClient, db_session, name):
    email = f"vis_{uuid.uuid4().hex}@example.com"
    assert client.post("/auth/register", json={"email": email, "password": "Passphrase!1"}).status_code == 201
    db_session.query(User).filter(User.email == email).update({"display_name": name})
    db_session.commit()
    login = client.post("/auth/login", json={"email": email, "password": "Passphrase!1"})
    assert login.status_code == 200
    auth = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.patch("/users/me", headers=auth, json={"visibility": "public"}).status_code == 200
    me = client.get("/users/me", headers=auth).json()
    assert (me["display_name"], me["visibility"]) == (name, "public")
    assert client.patch("/users/me", headers=auth, json={"display_name": "Ann"}).status_code == 200
