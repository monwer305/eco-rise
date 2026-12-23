"""What POST /activities/log returns and refuses: the caller's day for the activity (the gateway
adds it to everyone else's, so "you and N others" includes this log at once), the notes cap, and
metadata schemas the validator can't apply."""

from __future__ import annotations

import datetime as dt
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import update

from app.core.security import AuthenticatedUser
from app.models.activity import Activity
from app.models.user_activity import UserActivity
from app.schemas.submission import MAX_NOTES_LENGTH
from app.services import leaderboard_client
from eco_common.enums import UserRole
from tests.conftest import make_admin_user, make_regular_user
from tests.test_activity_endpoints import _get_app
from tests.test_impact import BIKE_IMPACT, BIKE_SCHEMA, _as


@pytest.fixture(autouse=True)
def quiet_leaderboard(monkeypatch):
    class Leaderboard:
        async def award_points(self, **kwargs) -> None:
            return None

    monkeypatch.setattr(leaderboard_client, "get_leaderboard_client", lambda: Leaderboard())


async def _activity(client: AsyncClient, session_factory, title: str, **extra) -> dict:
    _as(client, make_admin_user(), session_factory)
    body = {"title": title, "category": "ENERGY", "points": 5, **extra}
    created = await client.post("/activities/", json=body)
    assert created.status_code == 201, created.text
    return created.json()


@pytest.mark.asyncio
async def test_log_returns_my_day_for_the_activity_including_this_log(client: AsyncClient, session_factory):
    try:
        bike = await _activity(client, session_factory, "Cycle", metadata_schema=BIKE_SCHEMA, impact=BIKE_IMPACT)
        trees = await _activity(client, session_factory, "Plant", impact={"trees": 1})
        me = make_regular_user()
        someone = AuthenticatedUser(id=str(uuid.uuid4()), email="someone@example.com", roles=[UserRole.USER])

        _as(client, someone, session_factory)
        assert (await client.post("/activities/log", json={"activity_id": bike["id"], "attributes": {"distance_km": 50}})).status_code == 201

        _as(client, me, session_factory)
        # A log from yesterday doesn't count today
        old = await client.post("/activities/log", json={"activity_id": bike["id"], "attributes": {"distance_km": 100}})
        async with session_factory() as session:
            await session.execute(
                update(UserActivity)
                .where(UserActivity.id == uuid.UUID(old.json()["id"]))
                .values(created_at=dt.datetime.now(dt.UTC) - dt.timedelta(days=1, hours=1))
            )
            await session.commit()
        assert (await client.post("/activities/log", json={"activity_id": trees["id"]})).status_code == 201

        first = await client.post("/activities/log", json={"activity_id": bike["id"], "attributes": {"distance_km": 10}})
        assert first.status_code == 201, first.text
        today = dt.datetime.now(dt.UTC).date().isoformat()
        assert first.json()["today"] == {"day": today, "logs": 1, "impact": {"co2_kg": 2.1}}

        second = await client.post("/activities/log", json={"activity_id": bike["id"], "attributes": {"distance_km": 5}})
        assert second.json()["today"] == {"day": today, "logs": 2, "impact": {"co2_kg": 3.15}}

        planted = await client.post("/activities/log", json={"activity_id": trees["id"]})
        assert planted.json()["today"] == {"day": today, "logs": 2, "impact": {"trees": 2.0}}
    finally:
        _get_app(client).dependency_overrides.clear()


@pytest.mark.asyncio
async def test_an_idempotent_replay_returns_the_same_day(client: AsyncClient, session_factory):
    try:
        bike = await _activity(client, session_factory, "Cycle", metadata_schema=BIKE_SCHEMA, impact=BIKE_IMPACT)
        _as(client, make_regular_user(), session_factory)
        body = {"activity_id": bike["id"], "attributes": {"distance_km": 10}}
        headers = {"Idempotency-Key": str(uuid.uuid4())}
        first = await client.post("/activities/log", json=body, headers=headers)
        again = await client.post("/activities/log", json=body, headers=headers)
        assert again.headers.get("Idempotent-Replayed") == "true"
        assert again.json()["today"] == first.json()["today"] == {
            "day": dt.datetime.now(dt.UTC).date().isoformat(), "logs": 1, "impact": {"co2_kg": 2.1}
        }
    finally:
        _get_app(client).dependency_overrides.clear()


@pytest.mark.asyncio
async def test_notes_are_capped(client: AsyncClient, session_factory):
    try:
        activity = await _activity(client, session_factory, "Notes")
        _as(client, make_regular_user(), session_factory)
        fits = await client.post("/activities/log", json={"activity_id": activity["id"], "notes": "é" * MAX_NOTES_LENGTH})
        assert fits.status_code == 201, fits.text
        too_long = await client.post("/activities/log", json={"activity_id": activity["id"], "notes": "x" * (MAX_NOTES_LENGTH + 1)})
        assert too_long.status_code == 422
        assert "x" * 20 not in too_long.text  # the error names the rule, not the value
    finally:
        _get_app(client).dependency_overrides.clear()


BAD_SCHEMAS = [
    {"type": "object", "properties": {"distance_km": {"type": ["number", "null"]}}},
    {"type": ["object"]},
    {"type": "array"},
    {"type": "object", "properties": {"x": {"type": "number", "minimum": "0"}}},
    {"type": "object", "properties": ["x"]},
    {"type": "object", "required": "x"},
    {"type": "object", "properties": {"x": "number"}},
    {"type": "object", "properties": {"x": {"type": "string", "enum": "a"}}},
]


@pytest.mark.asyncio
@pytest.mark.parametrize("schema", BAD_SCHEMAS)
async def test_unsupported_metadata_schemas_are_refused_on_create_and_update(
    client: AsyncClient, session_factory, schema
):
    try:
        _as(client, make_admin_user(), session_factory)
        created = await client.post(
            "/activities/", json={"title": "Bad schema", "category": "OTHER", "points": 1, "metadata_schema": schema}
        )
        assert created.status_code == 422, created.text
        assert created.json()["error"]["message"].startswith("metadata_schema")

        good = await _activity(client, session_factory, "Good schema", metadata_schema=BIKE_SCHEMA)
        updated = await client.put(f"/activities/{good['id']}", json={"metadata_schema": schema})
        assert updated.status_code == 422, updated.text
    finally:
        _get_app(client).dependency_overrides.clear()


@pytest.mark.asyncio
async def test_a_schema_saved_before_validation_never_breaks_logging(client: AsyncClient, session_factory):
    try:
        activity = await _activity(client, session_factory, "Legacy")
        async with session_factory() as session:
            await session.execute(
                update(Activity)
                .where(Activity.id == uuid.UUID(activity["id"]))
                .values(metadata_schema={
                    "type": "object",
                    "required": ["distance_km", 3],
                    "properties": {"distance_km": {"type": ["number", "null"], "minimum": "0"}, "x": "y"},
                })
            )
            await session.commit()
        _as(client, make_regular_user(), session_factory)
        ok = await client.post("/activities/log", json={"activity_id": activity["id"], "attributes": {"distance_km": 4}})
        assert ok.status_code == 201, ok.text
        missing = await client.post("/activities/log", json={"activity_id": activity["id"], "attributes": {}})
        assert missing.status_code == 422
    finally:
        _get_app(client).dependency_overrides.clear()
