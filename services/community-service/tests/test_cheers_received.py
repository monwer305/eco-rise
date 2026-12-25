"""Cheers received (GET /community/me/cheers): "12 people cheered your ride". Counts only."""

from __future__ import annotations

import asyncio
import datetime as dt
import uuid

from fastapi.testclient import TestClient
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.models import ActivityDailyCheer
from tests.test_cheers import _cheer, _login
from tests.test_community import _event
from tests.test_user_data import _delete

def _today() -> dt.date:
    """Per test, not at import: a run that crosses UTC midnight must not compare two days."""
    return dt.datetime.now(dt.UTC).date()


def _mine(client: TestClient, **params) -> dict:
    response = client.get("/community/me/cheers", params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def _past_cheer(session_factory, day: dt.date, activity: uuid.UUID, user: uuid.UUID) -> None:
    async with session_factory() as session:
        await session.execute(
            pg_insert(ActivityDailyCheer).values(day=day, activity_id=activity, user_id=user).on_conflict_do_nothing()
        )
        await session.commit()


def test_cheers_from_others_count_mine_dont(client: TestClient) -> None:
    bike, trees, walk = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    me, bob, carol, dave = (uuid.uuid4() for _ in range(4))
    _event(client, me, bike)
    _event(client, me, bike)  # twice the same day: still one item
    _event(client, me, trees)
    _event(client, me, walk)  # nobody cheers it: left out
    _event(client, bob, bike)

    for cheerer in (bob, carol, me):  # my own cheer isn't one I received
        _login(client, cheerer)
        assert _cheer(client, bike).status_code == 200
    _login(client, carol)
    _cheer(client, trees)
    _login(client, dave)
    _cheer(client, trees)
    _cheer(client, trees)  # again the same day: once

    _login(client, me)
    today = _today()
    body = _mine(client)
    # Same day and count: ties are in activity id order
    assert body["items"] == sorted(
        [
            {"day": today.isoformat(), "activity_id": str(bike), "cheers": 2},
            {"day": today.isoformat(), "activity_id": str(trees), "cheers": 2},
        ],
        key=lambda item: item["activity_id"],
    )
    assert (body["total"], body["cheers"], body["people"], body["days"]) == (2, 4, 3, 30)
    assert body["since"] == (today - dt.timedelta(days=29)).isoformat()
    assert set(body["items"][0]) == {"day", "activity_id", "cheers"}  # never who

    # Bob logged the bike too: carol's and my cheer are his (his own isn't)
    _login(client, bob)
    assert [(i["activity_id"], i["cheers"]) for i in _mine(client)["items"]] == [(str(bike), 2)]

    # Someone who logged nothing has nothing
    _login(client, carol)
    assert _mine(client) == {"items": [], "total": 0, "limit": 50, "offset": 0, "days": 30,
                             "since": (today - dt.timedelta(days=29)).isoformat(), "cheers": 0, "people": 0}


def test_window_order_and_paging(client: TestClient, session_factory) -> None:
    bike = uuid.uuid4()
    me, bob = uuid.uuid4(), uuid.uuid4()
    now = dt.datetime.now(dt.UTC)
    today = now.date()
    for days_ago in (0, 3, 40):
        _event(client, me, bike, occurred_at=now - dt.timedelta(days=days_ago))
        asyncio.run(_past_cheer(session_factory, today - dt.timedelta(days=days_ago), bike, bob))
    # A cheer on a day I didn't log it doesn't count
    asyncio.run(_past_cheer(session_factory, today - dt.timedelta(days=5), bike, bob))

    _login(client, me)
    days = [i["day"] for i in _mine(client)["items"]]
    assert days == [today.isoformat(), (today - dt.timedelta(days=3)).isoformat()]  # newest first, 30 days
    assert [i["day"] for i in _mine(client, days=3)["items"]] == [today.isoformat()]  # today and 2 before
    whole = _mine(client, days=365)
    assert (whole["total"], whole["cheers"], whole["people"]) == (3, 3, 1)
    second = _mine(client, days=365, limit=1, offset=1)
    assert [i["day"] for i in second["items"]] == [(today - dt.timedelta(days=3)).isoformat()]
    assert second["total"] == 3 and second["cheers"] == 3

    for bad in ({"days": 0}, {"days": 366}, {"days": "x"}, {"limit": 0}):
        response = client.get("/community/me/cheers", params=bad)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"


def test_needs_a_token(client: TestClient) -> None:
    _login(client, None)
    assert client.get("/community/me/cheers").status_code == 401


def test_a_deleted_cheerer_no_longer_counts(client: TestClient) -> None:
    bike = uuid.uuid4()
    me, bob = uuid.uuid4(), uuid.uuid4()
    _event(client, me, bike)
    _login(client, bob)
    _cheer(client, bike)
    _login(client, me)
    assert _mine(client)["cheers"] == 1
    assert _delete(client, bob).status_code in (200, 204)
    assert _mine(client)["cheers"] == 0


def test_huge_offsets_are_a_422_not_a_database_error(client: TestClient) -> None:
    _login(client, uuid.uuid4())
    for path in ("/community/me/cheers", "/community/activities", "/leaderboard/global", "/leaderboard/monthly"):
        for offset in ("9223372036854775808", "10000001"):
            response = client.get(path, params={"offset": offset})
            assert response.status_code == 422, (path, response.text)
            assert response.json()["error"]["code"] == "validation_error"
        assert client.get(path, params={"offset": 10_000_000}).status_code == 200
