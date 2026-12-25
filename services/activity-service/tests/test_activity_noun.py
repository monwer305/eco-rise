"""An activity's optional countable noun ("38 of 100 bike rides")."""

from __future__ import annotations

import json

import pytest
import pytest_asyncio
from sqlalchemy import text

from app.api.deps import get_session
from app.core.security import get_current_user
from tests.conftest import make_admin_user
from tests.test_activity_endpoints import _get_app, _session_override

NOUN = {"one": "bike ride", "many": "bike rides"}
BIKE = {"title": "Bike to work", "category": "OTHER", "points": 5}


@pytest_asyncio.fixture
async def admin(client, session_factory):
    app, user = _get_app(client), make_admin_user()
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_session] = _session_override(session_factory)
    yield client
    app.dependency_overrides.clear()


async def _create(admin, **fields) -> dict:
    response = await admin.post("/activities/", json={**BIKE, **fields})
    assert response.status_code == 201, response.text
    return response.json()


@pytest.mark.asyncio
async def test_a_noun_is_in_every_answer(admin):
    created = await _create(admin, noun={"one": " bike ride ", "many": "bike rides"})
    url = f"/activities/{created['id']}"
    assert created["noun"] == NOUN
    assert (await admin.get(url)).json()["noun"] == NOUN
    assert (await admin.get("/activities/")).json()["items"][0]["noun"] == NOUN
    toggled = await admin.patch(f"{url}/activate", params={"is_active": True})
    assert toggled.json()["noun"] == NOUN


@pytest.mark.asyncio
async def test_an_update_keeps_replaces_or_clears_it(admin, db_session):
    created = await _create(admin, noun=NOUN, impact={"co2_kg": 1}, daily_limit=2)
    url = f"/activities/{created['id']}"

    assert (await admin.put(url, json={"points": 6})).json()["noun"] == NOUN
    ride = {"one": "ride", "many": "rides"}
    assert (await admin.put(url, json={"noun": ride})).json()["noun"] == ride
    cleared = (await admin.put(url, json={"noun": None, "impact": None, "daily_limit": None})).json()
    assert (cleared["noun"], cleared["impact"], cleared["daily_limit"]) == (None, None, None)
    # SQL NULL, not a JSON null
    assert await db_session.scalar(text("SELECT count(*) FROM activities WHERE noun IS NULL")) == 1


@pytest.mark.asyncio
async def test_without_one_it_is_null(admin, db_session):
    assert (await _create(admin))["noun"] is None
    assert (await _create(admin, title="Walk", noun=None))["noun"] is None
    assert await db_session.scalar(text("SELECT count(*) FROM activities WHERE noun IS NULL")) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("noun", [
    {}, "ride", {"one": "ride"}, {"one": "ride", "many": None}, {"one": "ride", "many": "  "},
    {"one": "ride", "many": "r" * 41}, {"one": "ride", "many": "bike\nrides"}, {"one": "ride", "many": "ri\u200bdes"},
    {"one": "\u3164", "many": "rides"}, {"one": "ride", "many": "\u0301"},
    {"one": "ride", "many": "rides\ud800"}, {"one": "ride", "many": "rides", "few": "rides"},
])
async def test_a_bad_noun_is_a_422_and_changes_nothing(admin, noun):
    created = await _create(admin, noun=NOUN)
    # As raw JSON: httpx can't encode a lone surrogate, a client can send one escaped
    send = {"headers": {"Content-Type": "application/json"}}
    refused = [
        await admin.post("/activities/", content=json.dumps({**BIKE, "title": "Other", "noun": noun}), **send),
        await admin.put(f"/activities/{created['id']}", content=json.dumps({"noun": noun}), **send),
    ]
    assert [r.status_code for r in refused] == [422, 422]
    assert refused[0].json()["error"]["code"] == "validation_error"
    page = (await admin.get("/activities/")).json()
    assert [a["noun"] for a in page["items"]] == [NOUN]


@pytest.mark.asyncio
async def test_a_blank_noun_from_before_the_rule_can_still_be_read(admin, db_session):
    created = await _create(admin, noun=NOUN)
    old = {"one": "\u3164", "many": "\u2800"}
    await db_session.execute(text("UPDATE activities SET noun = CAST(:noun AS jsonb)"), {"noun": json.dumps(old)})
    await db_session.commit()
    url = f"/activities/{created['id']}"
    assert (await admin.get(url)).json()["noun"] == old
    assert (await admin.get("/activities/")).json()["items"][0]["noun"] == old
    assert (await admin.put(url, json={"points": 7})).status_code == 200  # other fields can change
