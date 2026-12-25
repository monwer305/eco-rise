"""Real-world impact (Phase 1): defined per activity, computed per log, sent with the award."""

from __future__ import annotations

import runpy
from pathlib import Path

import pytest
from fastapi import HTTPException
from httpx import AsyncClient

from app.api.deps import get_session as get_session_dep
from app.config_utils import ConfigMapper
from app.core.security import AuthenticatedUser, get_current_user
from app.schemas.activity import ActivityCreate
from app.services import leaderboard_client, message_bus
from app.services.impact import MAX_IMPACT_PER_LOG, compute_impact, validate_impact
from tests.conftest import make_admin_user, make_regular_user
from tests.test_activity_endpoints import _get_app, _session_override

BIKE_IMPACT = {"co2_kg": {"per": "distance_km", "amount": 0.21}}
BIKE_SCHEMA = {
    "type": "object",
    "properties": {"distance_km": {"type": "number", "minimum": 0}},
    "required": ["distance_km"],
}


@pytest.mark.parametrize(
    "spec, attributes, expected",
    [
        (None, {}, {}),
        ({"trees": 1}, {}, {"trees": 1.0}),
        (BIKE_IMPACT, {"distance_km": 12}, {"co2_kg": 2.52}),
        (BIKE_IMPACT, {}, {}),  # missing attribute: nothing, not an error
        (BIKE_IMPACT, {"distance_km": "12"}, {}),  # not a number
        (BIKE_IMPACT, {"distance_km": True}, {}),
        (BIKE_IMPACT, {"distance_km": -5}, {}),  # never negative
        ({"co2_kg": 0, "trees": 2}, {}, {"trees": 2.0}),  # zeros dropped
        ({"water_l": {"per": "minutes", "amount": 9.5}, "co2_kg": 0.1}, {"minutes": 3}, {"water_l": 28.5, "co2_kg": 0.1}),
        (BIKE_IMPACT, {"distance_km": 1e12}, {"co2_kg": MAX_IMPACT_PER_LOG}),  # capped
        (BIKE_IMPACT, {"distance_km": 10**400}, {"co2_kg": MAX_IMPACT_PER_LOG}),  # no OverflowError
        (BIKE_IMPACT, {"distance_km": 1 / 3}, {"co2_kg": 0.07}),  # 3 decimals
    ],
)
def test_compute_impact(spec, attributes, expected):
    assert compute_impact(spec, attributes) == expected


@pytest.mark.parametrize(
    "spec",
    [
        {"smiles": 1},
        {"co2_kg": -1},
        {"co2_kg": "1"},
        {"co2_kg": True},
        {"co2_kg": {"amount": 1}},
        {"co2_kg": {"per": "", "amount": 1}},
        {"co2_kg": {"per": "km"}},
        {"co2_kg": {"per": "km", "amount": -0.2}},
        {"co2_kg": {"per": "km", "amount": 1, "max": 3}},
        {"co2_kg": [1]},
        {"trees": 0.5},  # trees are whole
        {"trees": 1.25},
        {"trees": {"per": "saplings", "amount": 1}},  # and only fixed per log
        {"trees": "1"},
        {"trees": 10**400},  # too big for a float: a 422, not an OverflowError
        {"co2_kg": 10**400},
        {"co2_kg": MAX_IMPACT_PER_LOG + 1},
        {"co2_kg": {"per": "km", "amount": 10**400}},
    ],
)
def test_invalid_impact_definitions_are_rejected(spec):
    with pytest.raises(HTTPException) as exc:
        validate_impact(spec)
    assert exc.value.status_code == 422


def _as(client: AsyncClient, user: AuthenticatedUser, session_factory) -> None:
    app = _get_app(client)

    async def override_user() -> AuthenticatedUser:
        return user

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_session_dep] = _session_override(session_factory)


@pytest.mark.asyncio
async def test_impact_from_definition_to_my_stats(client: AsyncClient, session_factory, monkeypatch):
    sent: list[dict] = []

    class Leaderboard:
        async def award_points(self, **kwargs) -> None:
            sent.append(kwargs)

    monkeypatch.setattr(leaderboard_client, "get_leaderboard_client", lambda: Leaderboard())
    try:
        _as(client, make_admin_user(), session_factory)
        created = await client.post(
            "/activities/",
            json={"title": "Cycle to work", "category": "ENERGY", "points": 5,
                  "metadata_schema": BIKE_SCHEMA, "impact": BIKE_IMPACT},
        )
        assert created.status_code == 201, created.text
        activity = created.json()
        assert activity["impact"] == BIKE_IMPACT

        user = make_regular_user()
        _as(client, user, session_factory)
        first = await client.post("/activities/log", json={"activity_id": activity["id"], "attributes": {"distance_km": 12}})
        second = await client.post("/activities/log", json={"activity_id": activity["id"], "attributes": {"distance_km": 3}})
        assert first.status_code == 201, first.text
        assert first.json()["impact"] == {"co2_kg": 2.52}
        assert second.json()["impact"] == {"co2_kg": 0.63}

        # The award carries the activity and its impact to the shared counters
        assert [(e["event_id"], e["activity_id"], e["impact"]) for e in sent] == [
            (first.json()["id"], activity["id"], {"co2_kg": 2.52}),
            (second.json()["id"], activity["id"], {"co2_kg": 0.63}),
        ]

        stats = (await client.get("/activities/my/stats")).json()
        assert stats == {"total_points": 10, "total_logs": 2, "impact": {"co2_kg": 3.15}}

        # Changing the activity later doesn't rewrite what was already logged
        _as(client, make_admin_user(), session_factory)
        updated = await client.put(f"/activities/{activity['id']}", json={"impact": {"co2_kg": {"per": "distance_km", "amount": 1}}})
        assert updated.status_code == 200, updated.text
        _as(client, user, session_factory)
        assert (await client.get("/activities/my/stats")).json()["impact"] == {"co2_kg": 3.15}
    finally:
        _get_app(client).dependency_overrides.clear()


@pytest.mark.asyncio
async def test_admin_gets_a_clear_error_for_a_bad_definition(client: AsyncClient, session_factory):
    try:
        _as(client, make_admin_user(), session_factory)
        response = await client.post(
            "/activities/",
            json={"title": "Bad impact", "category": "OTHER", "points": 1, "impact": {"smiles": 1}},
        )
        assert response.status_code == 422
        assert "Unknown impact metric 'smiles'" in response.json()["error"]["message"]
    finally:
        _get_app(client).dependency_overrides.clear()


def test_whole_trees_are_fine():
    validate_impact({"trees": 3})
    validate_impact({"trees": 2.0, "co2_kg": 0.5})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("impact", "message"),
    [
        ({"trees": 0.5}, "whole number"),
        ({"trees": {"per": "saplings", "amount": 1}}, "whole number"),
        ({"trees": 10**400}, "at most"),
    ],
)
async def test_fractional_or_per_unit_trees_are_422_on_save(client: AsyncClient, session_factory, impact, message):
    try:
        _as(client, make_admin_user(), session_factory)
        body = {"title": "Plant", "category": "OTHER", "points": 1}
        created = await client.post("/activities/", json={**body, "impact": impact})
        assert created.status_code == 422, created.text
        assert message in created.json()["error"]["message"]

        activity = (await client.post("/activities/", json={**body, "impact": {"trees": 1}})).json()
        updated = await client.put(f"/activities/{activity['id']}", json={"impact": impact})
        assert updated.status_code == 422, updated.text
    finally:
        _get_app(client).dependency_overrides.clear()


@pytest.mark.asyncio
async def test_rabbitmq_event_carries_activity_and_impact(client: AsyncClient, session_factory, monkeypatch):
    monkeypatch.setattr(ConfigMapper.get(), "RABBITMQ_URL", "amqp://guest:guest@rabbitmq:5672/")
    published: list[dict] = []

    async def fake_publish(**kwargs) -> None:
        published.append(kwargs)

    monkeypatch.setattr(message_bus, "publish_activity_logged", fake_publish)
    try:
        _as(client, make_admin_user(), session_factory)
        activity = (await client.post(
            "/activities/", json={"title": "Plant a tree", "category": "OTHER", "points": 0, "impact": {"trees": 1}}
        )).json()
        _as(client, make_regular_user(), session_factory)
        logged = await client.post("/activities/log", json={"activity_id": activity["id"]})
        assert logged.status_code == 201, logged.text
    finally:
        _get_app(client).dependency_overrides.clear()

    [event] = published
    assert event["activity_id"] == activity["id"]
    assert event["points"] == 0 and event["impact"] == {"trees": 1.0}


def test_the_dev_seed_passes_the_rules():
    """`make seed` stopped half-way when the rule for trees became stricter."""
    path = Path(__file__).resolve().parents[3] / "tests" / "blackbox" / "dev_seed.py"
    seed = runpy.run_path(str(path))
    assert len(seed["CATALOGUE"]) == 14
    for activity in seed["CATALOGUE"]:
        body = ActivityCreate.model_validate({key: value for key, value in activity.items() if key != "sample"})
        validate_impact(body.impact)
