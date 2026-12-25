"""The activity a challenge is about, asked from activity-service (ADR 0013)."""

from __future__ import annotations

import logging
import uuid

import httpx
import pytest
import respx

from app.circles.activities import ActivitiesUnavailable, find
from app.config_utils import ConfigMapper

BIKE = uuid.uuid4()
ACTIVITY = {"id": str(BIKE), "title": "Bike to work", "is_active": True}


@pytest.fixture
def catalogue(monkeypatch):
    monkeypatch.setattr(ConfigMapper.get(), "ACTIVITY_SERVICE_URL", "http://activities/")
    with respx.mock(assert_all_called=False) as router:
        yield router.get(f"http://activities/activities/{BIKE}")


@pytest.mark.asyncio
async def test_the_title_or_none(catalogue) -> None:
    for answer, title in (
        (httpx.Response(200, json=ACTIVITY), "Bike to work"),
        (httpx.Response(200, json=ACTIVITY | {"is_active": False}), None),
        (httpx.Response(404), None),  # retired, or never there
    ):
        catalogue.side_effect = [answer]
        found = await find(BIKE)
        assert (found and found.title) == title
    assert "X-Internal-Secret" not in catalogue.calls.last.request.headers  # the catalogue is public


@pytest.mark.asyncio
async def test_its_noun_or_none(catalogue, caplog) -> None:
    ride = {"one": "bike ride", "many": "bike rides"}
    catalogue.respond(200, json=ACTIVITY | {"noun": ride})
    assert (await find(BIKE)).noun.model_dump() == ride
    for noun in (None, {}, [], "ride", 1, {"one": "ride"}, {"one": "ride", "many": 2}, {"one": "ride", "many": ""},
                 {"one": "ride", "many": "secret\nword"}, {"one": "ride", "many": "r" * 41}):
        catalogue.respond(200, json=ACTIVITY | {"noun": noun})
        found = await find(BIKE)
        assert (found.title, found.noun) == ("Bike to work", None)
    assert caplog.text.count("Activity noun ignored") == 9 and "secret" not in caplog.text


@pytest.mark.asyncio
async def test_any_other_answer_is_no_answer(catalogue, monkeypatch, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    for answer in (
        httpx.Response(500), httpx.Response(302), httpx.Response(200, text="?"), httpx.Response(200, json=[]),
        httpx.Response(200, json={"title": "Bike to work"}), httpx.ReadTimeout("slow"), httpx.ConnectError("down"),
    ):
        catalogue.side_effect = [answer]
        with pytest.raises(ActivitiesUnavailable):
            await find(BIKE)
    assert caplog.text.count("Activity lookup failed") == 7
    monkeypatch.setattr(ConfigMapper.get(), "ACTIVITY_SERVICE_URL", None)
    with pytest.raises(ActivitiesUnavailable):
        await find(BIKE)
    assert catalogue.call_count == 7
