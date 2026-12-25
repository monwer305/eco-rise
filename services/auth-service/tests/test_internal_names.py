"""POST /internal/users/names (ADR 0013): names for people who share a circle, whatever their
visibility. Nothing else about them, and nothing about who was left out or why."""

from __future__ import annotations

import logging
import uuid

import pytest
from fastapi.testclient import TestClient

from app.config_utils import ConfigMapper
from app.models import User

SECRET = "names-test-secret"
URL = "/internal/users/names"


@pytest.fixture(autouse=True)
def internal_secret(test_settings, monkeypatch):
    monkeypatch.setattr(test_settings, "INTERNAL_SECRET", SECRET)
    assert ConfigMapper.get().INTERNAL_SECRET == SECRET


@pytest.fixture
def add_user(db_session):
    def _add(name: str | None, **fields) -> str:
        user = User(email=f"names_{uuid.uuid4().hex}@example.com", password_hash="x", display_name=name, **fields)
        db_session.add(user)
        db_session.commit()
        return str(user.id)

    return _add


def _names(client: TestClient, ids: list[str]):
    return client.post(URL, json={"ids": ids}, headers={"X-Internal-Secret": SECRET})


def test_names_ignore_visibility_and_carry_nothing_else(client: TestClient, add_user):
    anonymous, public = add_user("Ben", visibility="anonymous"), add_user("Ana", visibility="public")
    response = _names(client, [anonymous, public, anonymous])  # a duplicate is returned once
    assert response.status_code == 200
    expected = [{"id": anonymous, "name": "Ben"}, {"id": public, "name": "Ana"}]
    assert sorted(response.json()["items"], key=lambda i: i["name"]) == sorted(expected, key=lambda i: i["name"])
    assert set(response.json()) == {"items"}


def test_people_without_a_name_to_show_are_left_out_alike(client: TestClient, add_user):
    left_out = [
        str(uuid.uuid4()),
        add_user("Inactive", is_active=False),
        add_user("Disabled", disabled=True),
        add_user(None),
        add_user(""),
        add_user(" \t\u00a0"),
        *(add_user(name) for name in ("\u3164", "A\u202enn", "A\u200bnn", "\u0301")),  # from before the rule for names
    ]
    bodies = [_names(client, [user_id]) for user_id in left_out]
    assert {(r.status_code, r.text) for r in bodies} == {(200, '{"items":[]}')}
    shown = add_user("Mira")
    assert _names(client, [*left_out, shown]).json() == {"items": [{"id": shown, "name": "Mira"}]}


def test_one_to_two_hundred_ids(client: TestClient):
    assert _names(client, []).status_code == 422
    assert _names(client, [str(uuid.uuid4()) for _ in range(200)]).status_code == 200
    assert _names(client, [str(uuid.uuid4()) for _ in range(201)]).status_code == 422


GOOD = b'{"ids": ["00000000-0000-4000-8000-000000000000"]}'
BAD_BODIES = [b"", b"{not json", b'{"ids": ["\xff"]}', b"[]", b'{"ids": []}', b'{"ids": ["x"]}', GOOD[:-1] + b', "why": 1}']


@pytest.mark.parametrize("body", [GOOD, *BAD_BODIES])
@pytest.mark.parametrize("secret", [None, b"", b"wrong", "s\u00e9cret".encode(), b"\xff"])
def test_without_the_secret_it_is_always_401(client: TestClient, body: bytes, secret: bytes | None):
    headers = {"Content-Type": "application/json"}
    if secret is not None:
        headers["X-Internal-Secret"] = secret
    response = client.post(URL, content=body, headers=headers)
    assert response.status_code == 401
    assert response.json() == {"error": {"code": "unauthorized", "message": "Not authenticated"}}


def test_an_unset_secret_never_opens_it(client: TestClient, test_settings, monkeypatch):
    monkeypatch.setattr(test_settings, "INTERNAL_SECRET", "")
    assert client.post(URL, content=GOOD, headers={"X-Internal-Secret": ""}).status_code == 401


@pytest.mark.parametrize("body", BAD_BODIES)
def test_bad_bodies_are_refused_with_the_secret(client: TestClient, body: bytes):
    headers = {"X-Internal-Secret": SECRET, "Content-Type": "application/json"}
    response = client.post(URL, content=body, headers=headers)
    assert response.status_code == (400 if b"\xff" in body else 422)  # 400: not UTF-8
    assert set(response.json()) == {"error"}


def test_ids_and_names_are_never_logged_or_echoed(client: TestClient, add_user, caplog):
    user_id, unknown, name = add_user("Zqmirabel"), str(uuid.uuid4()), "Zqmirabel"
    headers = {"X-Internal-Secret": SECRET}
    caplog.set_level(logging.DEBUG)

    assert _names(client, [user_id, unknown]).json()["items"][0]["name"] == name
    refused = [
        _names(client, [user_id, f"{unknown}-{name}"]),  # not a UUID
        _names(client, [user_id] * 201),
        client.post(URL, json={"ids": [user_id], "name": name}, headers=headers),
        client.post(URL, json=[user_id, name], headers=headers),
        client.post(URL, content=f'{{"ids": ["{user_id}", "{name}"', headers=headers),
        client.post(URL, json={"ids": [user_id, unknown]}, headers={"X-Internal-Secret": "wrong"}),
    ]
    assert [r.status_code for r in refused] == [422] * 5 + [401]

    logs = "\n".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)
    assert URL in logs  # the capture works: httpx logs each request line
    for text in (logs, *(r.text for r in refused)):
        for private in (user_id, unknown, name):
            assert private not in text and private.replace("-", "") not in text
