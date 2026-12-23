"""App settings (Phase 2, ADR 0009): units, time zone, language, notifications."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.models import User
from app.user_settings import UserSettingsPatch, effective_settings, merge_settings

PASSWORD = "Passphrase!1"
DEFAULTS = {
    "units": "metric",
    "time_zone": "UTC",
    "language": "en",
    "notifications": {"cheers": True, "milestones": True, "weekly_story": True, "product_email": False},
}


def _user(client: TestClient) -> tuple[str, dict]:
    email = f"set_{uuid.uuid4().hex}@example.com"
    created = client.post("/auth/register", json={"email": email, "password": PASSWORD})
    assert created.status_code == 201, created.text
    token = client.post("/auth/login", json={"email": email, "password": PASSWORD}).json()["access_token"]
    return created.json()["id"], {"Authorization": f"Bearer {token}"}


def test_everyone_starts_with_the_defaults(client: TestClient):
    _, auth = _user(client)
    response = client.get("/users/me/settings", headers=auth)
    assert response.status_code == 200
    assert response.json() == DEFAULTS
    # Product email is opt-in.
    assert response.json()["notifications"]["product_email"] is False
    assert client.get("/users/me", headers=auth).json()["settings"] == DEFAULTS


def test_patch_merges_and_returns_the_full_settings(client: TestClient, db_session):
    user_id, auth = _user(client)
    first = client.patch("/users/me/settings", headers=auth, json={"units": "imperial", "notifications": {"cheers": False}})
    assert first.status_code == 200, first.text
    assert first.json() == {**DEFAULTS, "units": "imperial", "notifications": {**DEFAULTS["notifications"], "cheers": False}}

    second = client.patch(
        "/users/me/settings", headers=auth, json={"time_zone": "Europe/Berlin", "notifications": {"product_email": True}}
    )
    assert second.json() == {
        "units": "imperial",  # kept
        "time_zone": "Europe/Berlin",
        "language": "en",
        "notifications": {"cheers": False, "milestones": True, "weekly_story": True, "product_email": True},
    }
    assert client.get("/users/me/settings", headers=auth).json() == second.json()
    # Only the person's own choices are stored; the rest stays default.
    stored = db_session.get(User, uuid.UUID(user_id)).settings
    assert stored == {"units": "imperial", "time_zone": "Europe/Berlin", "notifications": {"cheers": False, "product_email": True}}


def test_null_puts_a_setting_back_to_its_default(client: TestClient):
    _, auth = _user(client)
    client.patch("/users/me/settings", headers=auth, json={"units": "imperial", "notifications": {"cheers": False}})
    back = client.patch("/users/me/settings", headers=auth, json={"units": None, "notifications": {"cheers": None}})
    assert back.json() == DEFAULTS
    assert client.patch("/users/me/settings", headers=auth, json={}).json() == DEFAULTS


def test_invalid_values_and_unknown_keys_are_422(client: TestClient):
    _, auth = _user(client)
    for body in (
        {"time_zone": "Mars/Olympus"},
        {"time_zone": "../../etc/passwd"},
        {"units": "furlongs"},
        {"language": "xx"},
        {"theme": "dark"},
        {"notifications": {"carrier_pigeon": True}},
        {"notifications": {"cheers": "maybe"}},
        # Strict booleans: no coercion of strings or numbers.
        {"notifications": {"cheers": "yes"}},
        {"notifications": {"cheers": "true"}},
        {"notifications": {"milestones": 1}},
        {"notifications": {"product_email": 0}},
    ):
        response = client.patch("/users/me/settings", headers=auth, json=body)
        assert response.status_code == 422, body
        assert response.json()["error"]["code"] == "validation_error"
    assert client.get("/users/me/settings", headers=auth).json() == DEFAULTS


def test_settings_need_a_login(client: TestClient):
    assert client.get("/users/me/settings").status_code in (401, 403)
    assert client.patch("/users/me/settings", json={"units": "imperial"}).status_code in (401, 403)


def test_settings_are_in_the_export(client: TestClient):
    _, auth = _user(client)
    client.patch("/users/me/settings", headers=auth, json={"language": "en", "notifications": {"weekly_story": False}})
    export = client.get("/users/me/export", headers=auth).json()
    assert export["settings"]["notifications"]["weekly_story"] is False
    assert export["avatar_url"] is None


def test_stored_values_that_no_longer_validate_fall_back_to_defaults():
    stored = {"units": "cubits", "time_zone": "Gone/Zone", "language": "en", "notifications": {"cheers": "x", "old": True}}
    assert effective_settings(stored).model_dump() == DEFAULTS
    assert effective_settings(None).model_dump() == DEFAULTS


def test_merge_keeps_other_nested_choices():
    stored = {"notifications": {"cheers": False, "milestones": False}}
    merged = merge_settings(stored, UserSettingsPatch.model_validate({"notifications": {"milestones": None}}))
    assert merged == {"notifications": {"cheers": False}}
    assert merge_settings(merged, UserSettingsPatch.model_validate({"notifications": None})) == {}
