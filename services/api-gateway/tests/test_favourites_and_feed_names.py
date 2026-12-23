"""/v1/me/favourites (pass-through) and the activity names added to the community feed."""

from __future__ import annotations

import json
import uuid

import pytest
import respx
from httpx import Response

from app.services import activity_names
from tests.conftest import ACTIVITY, LEADERBOARD

BEARER = {"Authorization": "Bearer token-abc"}
CATALOGUE = f"{ACTIVITY}/activities/"


# --- favourites ---


@pytest.mark.asyncio
@respx.mock
async def test_favourites_are_passed_through_with_the_token(client):
    get = respx.get(f"{ACTIVITY}/activities/my/favourites").mock(return_value=Response(200, json={"items": []}))
    put = respx.put(f"{ACTIVITY}/activities/my/favourites").mock(return_value=Response(200, json={"items": []}))
    ids = [str(uuid.uuid4())]

    assert (await client.get("/v1/me/favourites", headers=BEARER)).json() == {"items": []}
    assert get.calls.last.request.headers["authorization"] == BEARER["Authorization"]
    assert (await client.put("/v1/me/favourites", headers=BEARER, json={"activity_ids": ids})).status_code == 200
    assert json.loads(put.calls.last.request.content) == {"activity_ids": ids}


@pytest.mark.asyncio
@respx.mock
async def test_favourites_pass_on_the_services_422_and_need_a_token(client):
    body = {"error": {"code": "unknown_activity", "message": "One of these activities can't be a favourite."}}
    put = respx.put(f"{ACTIVITY}/activities/my/favourites").mock(return_value=Response(422, json=body))
    response = await client.put("/v1/me/favourites", headers=BEARER, json={"activity_ids": [str(uuid.uuid4())]})
    assert response.status_code == 422 and response.json() == body

    assert (await client.get("/v1/me/favourites")).status_code == 401
    assert (await client.put("/v1/me/favourites", json={"activity_ids": []})).status_code == 401
    assert put.call_count == 1


# --- names in the community feed ---


def _activity(activity_id: str, title: str, category: str = "OTHER") -> dict:
    return {"id": activity_id, "title": title, "category": category}


def _catalogue(*activities: dict, total: int | None = None, limit: int = 200, offset: int = 0) -> Response:
    return Response(
        200, json={"items": list(activities), "total": len(activities) if total is None else total, "limit": limit, "offset": offset}
    )


def _feed(*ids: str) -> Response:
    return Response(200, json={"items": [{"activity_id": i, "people": 2} for i in ids], "total": len(ids), "limit": 50, "offset": 0})


@pytest.mark.asyncio
@respx.mock
async def test_feed_items_get_titles_and_categories_from_one_catalogue_read(client):
    bike, bottle, gone = (str(uuid.uuid4()) for _ in range(3))
    respx.get(f"{LEADERBOARD}/community/activities").mock(return_value=_feed(bike, bottle, gone))
    catalogue = respx.get(CATALOGUE).mock(
        return_value=_catalogue(_activity(bike, "Bike to work", "ENERGY"), _activity(bottle, "Refill a bottle"))
    )

    response = await client.get("/v1/community/activities", params={"period": "today"})
    assert response.status_code == 200
    items = response.json()["items"]
    assert [(i["title"], i["category"]) for i in items] == [
        ("Bike to work", "ENERGY"),
        ("Refill a bottle", "OTHER"),
        (None, None),  # no longer listed
    ]
    assert items[0]["people"] == 2 and response.json()["total"] == 3
    assert catalogue.call_count == 1
    assert catalogue.calls.last.request.url.params["limit"] == "200"


@pytest.mark.asyncio
@respx.mock
async def test_names_are_cached_between_requests(client, monkeypatch):
    bike = str(uuid.uuid4())
    respx.get(f"{LEADERBOARD}/community/activities").mock(return_value=_feed(bike))
    respx.get(f"{LEADERBOARD}/community/activities/{bike}").mock(return_value=Response(200, json={"activity_id": bike, "people": 1}))
    catalogue = respx.get(CATALOGUE).mock(return_value=_catalogue(_activity(bike, "Bike to work")))

    for _ in range(5):
        assert (await client.get("/v1/community/activities")).json()["items"][0]["title"] == "Bike to work"
    one = (await client.get(f"/v1/community/activities/{bike}")).json()
    assert one["title"] == "Bike to work" and one["category"] == "OTHER" and one["people"] == 1
    assert catalogue.call_count == 1

    # After the TTL, read again
    clock = [activity_names.time.monotonic() + 61]
    monkeypatch.setattr(activity_names.time, "monotonic", lambda: clock[0])
    await client.get("/v1/community/activities")
    assert catalogue.call_count == 2


@pytest.mark.asyncio
@respx.mock
async def test_an_unknown_id_refreshes_early_but_not_more_than_every_few_seconds(client, monkeypatch):
    old, new = str(uuid.uuid4()), str(uuid.uuid4())
    feed = respx.get(f"{LEADERBOARD}/community/activities").mock(return_value=_feed(old))
    catalogue = respx.get(CATALOGUE).mock(return_value=_catalogue(_activity(old, "Old")))
    await client.get("/v1/community/activities")

    now = activity_names.time.monotonic()
    clock = [now + 1]
    monkeypatch.setattr(activity_names.time, "monotonic", lambda: clock[0])
    feed.mock(return_value=_feed(old, new))
    catalogue.mock(return_value=_catalogue(_activity(old, "Old"), _activity(new, "New")))
    # Within MIN_REFRESH_SECONDS of the last read: no new read, the new one is null for now
    assert [i["title"] for i in (await client.get("/v1/community/activities")).json()["items"]] == ["Old", None]
    assert catalogue.call_count == 1

    clock[0] = now + 6
    assert [i["title"] for i in (await client.get("/v1/community/activities")).json()["items"]] == ["Old", "New"]
    assert catalogue.call_count == 2
    # A row that will never be found doesn't make it read again and again
    feed.mock(return_value=_feed(old, new, str(uuid.uuid4())))
    for _ in range(3):
        await client.get("/v1/community/activities")
    assert catalogue.call_count == 2


@pytest.mark.asyncio
@respx.mock
async def test_a_big_catalogue_is_read_page_by_page_up_to_the_cap(client, monkeypatch):
    from app.config_utils import ConfigMapper

    monkeypatch.setattr(ConfigMapper.get(), "ACTIVITY_NAMES_MAX", 400)
    first = [_activity(str(uuid.uuid4()), f"A{i}") for i in range(200)]
    second = [_activity(str(uuid.uuid4()), f"B{i}") for i in range(200)]
    pages = {"0": _catalogue(*first, total=900), "200": _catalogue(*second, total=900, offset=200)}
    catalogue = respx.get(CATALOGUE).mock(side_effect=lambda request: pages[request.url.params["offset"]])
    respx.get(f"{LEADERBOARD}/community/activities").mock(return_value=_feed(second[-1]["id"]))

    assert (await client.get("/v1/community/activities")).json()["items"][0]["title"] == "B199"
    assert catalogue.call_count == 2  # capped at ACTIVITY_NAMES_MAX, not all 900


@pytest.mark.asyncio
@respx.mock
async def test_the_feed_never_fails_because_of_names(client, monkeypatch):
    bike = str(uuid.uuid4())
    respx.get(f"{LEADERBOARD}/community/activities").mock(return_value=_feed(bike))
    catalogue = respx.get(CATALOGUE).mock(return_value=Response(500))

    response = await client.get("/v1/community/activities")
    assert response.status_code == 200
    assert response.json()["items"][0] | {} == {"activity_id": bike, "people": 2, "title": None, "category": None}

    # Once loaded, a later failure keeps the last names
    clock = [activity_names.time.monotonic() + 6]
    monkeypatch.setattr(activity_names.time, "monotonic", lambda: clock[0])
    catalogue.mock(return_value=_catalogue(_activity(bike, "Bike")))
    assert (await client.get("/v1/community/activities")).json()["items"][0]["title"] == "Bike"
    clock[0] += 120
    catalogue.mock(side_effect=lambda request: Response(200, json=["not", "a", "page"]))
    assert (await client.get("/v1/community/activities")).json()["items"][0]["title"] == "Bike"


@pytest.mark.asyncio
@respx.mock
async def test_errors_and_unknown_shapes_pass_through_untouched(client):
    activity_id = str(uuid.uuid4())
    catalogue = respx.get(CATALOGUE).mock(return_value=_catalogue())
    error = {"error": {"code": "validation_error", "message": "Request is invalid"}}
    respx.get(f"{LEADERBOARD}/community/activities").mock(return_value=Response(422, json=error))
    respx.get(f"{LEADERBOARD}/community/activities/{activity_id}").mock(return_value=Response(200, json={"people": 1}))

    response = await client.get("/v1/community/activities", params={"period": "decade"})
    assert response.status_code == 422 and response.json() == error
    assert (await client.get(f"/v1/community/activities/{activity_id}")).json() == {"people": 1}
    assert not catalogue.called


@pytest.mark.asyncio
@respx.mock
async def test_ids_unknown_after_a_read_never_trigger_an_early_refresh(client, monkeypatch):
    """Deactivated or deleted activities stay in the counters: they mustn't cause a catalogue
    read every few seconds. They're looked for again at the regular refresh only."""
    listed, gone = str(uuid.uuid4()), str(uuid.uuid4())
    respx.get(f"{LEADERBOARD}/community/activities").mock(return_value=_feed(listed, gone))
    catalogue = respx.get(CATALOGUE).mock(return_value=_catalogue(_activity(listed, "Listed")))
    await client.get("/v1/community/activities")
    assert catalogue.call_count == 1

    start = activity_names.time.monotonic()
    clock = [start]
    monkeypatch.setattr(activity_names.time, "monotonic", lambda: clock[0])
    for seconds in (6, 12, 30, 59):
        clock[0] = start + seconds
        items = (await client.get("/v1/community/activities")).json()["items"]
        assert [i["title"] for i in items] == ["Listed", None]
    assert catalogue.call_count == 1

    clock[0] = start + 61  # the regular refresh finds it again if it's back
    catalogue.mock(return_value=_catalogue(_activity(listed, "Listed"), _activity(gone, "Back again")))
    assert [i["title"] for i in (await client.get("/v1/community/activities")).json()["items"]] == ["Listed", "Back again"]
    assert catalogue.call_count == 2


@pytest.mark.asyncio
async def test_with_names_loaded_only_the_refresher_waits(monkeypatch):
    import asyncio

    from app.services.activity_names import ActivityNames

    names = ActivityNames(client=None)  # type: ignore[arg-type]
    names._names = {"a": ("Bike", "ENERGY")}  # pylint: disable=protected-access
    names._loaded_at = names._tried_at = activity_names.time.monotonic() - 3600  # pylint: disable=protected-access
    release = asyncio.Event()
    refreshes: list[int] = []

    async def slow_refresh() -> None:
        refreshes.append(1)
        await release.wait()

    monkeypatch.setattr(names, "_refresh", slow_refresh)
    refresher = asyncio.create_task(names.lookup({"a"}))
    await asyncio.sleep(0)  # it holds the lock now, waiting for the catalogue
    others = await asyncio.wait_for(asyncio.gather(*(names.lookup({"a", "new"}) for _ in range(5))), timeout=1)
    assert others == [{"a": ("Bike", "ENERGY")}] * 5  # answered at once, with the stale names
    assert not refresher.done() and refreshes == [1]
    release.set()
    assert await refresher == {"a": ("Bike", "ENERGY")}


@pytest.mark.asyncio
async def test_before_the_first_read_everyone_waits_for_it(monkeypatch):
    import asyncio

    from app.services.activity_names import ActivityNames

    names = ActivityNames(client=None)  # type: ignore[arg-type]
    calls: list[int] = []

    async def refresh() -> None:
        calls.append(1)
        await asyncio.sleep(0.05)
        names._names, names._loaded_at = {"a": ("Bike", "ENERGY")}, activity_names.time.monotonic()  # pylint: disable=protected-access
        names._tried_at = names._loaded_at  # pylint: disable=protected-access

    monkeypatch.setattr(names, "_refresh", refresh)
    results = await asyncio.gather(*(names.lookup({"a"}) for _ in range(5)))
    assert results == [{"a": ("Bike", "ENERGY")}] * 5 and calls == [1]


def test_the_missing_set_is_capped(monkeypatch):
    from app.services.activity_names import ActivityNames

    monkeypatch.setattr(activity_names, "MAX_MISSING", 3)
    names = ActivityNames(client=None)  # type: ignore[arg-type]
    names._loaded_at = 1.0  # pylint: disable=protected-access
    names._remember_missing({"a", "b"})  # pylint: disable=protected-access
    names._remember_missing({"c", "d"})  # pylint: disable=protected-access
    assert names._missing == {"c", "d"}  # pylint: disable=protected-access


@pytest.mark.asyncio
@respx.mock
async def test_feed_passes_the_token_on_so_others_and_cheered_are_filled(client):
    route = respx.get(f"{LEADERBOARD}/community/activities").mock(return_value=_feed())
    respx.get(CATALOGUE).mock(return_value=_catalogue())
    await client.get("/v1/community/activities", headers=BEARER)
    assert route.calls.last.request.headers["authorization"] == BEARER["Authorization"]
    await client.get("/v1/community/activities")
    assert "authorization" not in route.calls.last.request.headers
