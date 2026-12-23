"""Favourite activities: GET/PUT /activities/my/favourites, export and account deletion."""

from __future__ import annotations

import asyncio
import uuid

import pytest
from sqlalchemy import func, select

from app.api.routes import favourites as favourites_routes
from app.core.security import AuthenticatedUser
from eco_common.enums import UserRole
from app.models.activity import Activity
from app.models.favourite_activity import FavouriteActivity
from tests.conftest import make_admin_user, make_regular_user
from tests.test_account_data import SECRET, _activity, _as, _count
from tests.test_activity_endpoints import _get_app

PATH = "/activities/my/favourites"


@pytest.fixture()
def as_user(client, session_factory):
    """Make requests as ``user`` (None: anonymous); overrides are cleared afterwards."""

    def _set(user: AuthenticatedUser | None = None) -> None:
        _as(client, user or make_regular_user(), session_factory)

    yield _set
    _get_app(client).dependency_overrides.clear()


async def _set_active(session_factory, activity: Activity, active: bool) -> None:
    async with session_factory() as session:
        row = await session.get(Activity, activity.id)
        row.is_active = active
        await session.commit()


def _ids(response) -> list[str]:
    return [item["id"] for item in response.json()["items"]]


@pytest.mark.asyncio
async def test_put_replaces_the_list_and_get_returns_it_in_order(client, db_session, as_user):
    a, b, c = [await _activity(db_session, name) for name in ("Bike", "Bottle", "Bus")]
    as_user()
    assert (await client.get(PATH)).json() == {"items": []}

    put = await client.put(PATH, json={"activity_ids": [str(c.id), str(a.id), str(b.id)]})
    assert put.status_code == 200, put.text
    assert _ids(put) == [str(c.id), str(a.id), str(b.id)]
    item = put.json()["items"][0]
    # The same fields as a catalogue item
    catalogue = (await client.get(f"/activities/{c.id}")).json()
    assert item == catalogue

    got = await client.get(PATH)
    assert got.status_code == 200 and _ids(got) == _ids(put)

    assert _ids(await client.put(PATH, json={"activity_ids": [str(b.id)]})) == [str(b.id)]
    assert _ids(await client.get(PATH)) == [str(b.id)]
    assert (await client.put(PATH, json={"activity_ids": []})).json() == {"items": []}


@pytest.mark.asyncio
async def test_favourites_are_per_person(client, db_session, as_user, session_factory):
    a = await _activity(db_session)
    as_user()
    await client.put(PATH, json={"activity_ids": [str(a.id)]})
    other = AuthenticatedUser(id=str(uuid.uuid4()), email="o@example.com", roles=[UserRole.USER])
    as_user(other)
    assert (await client.get(PATH)).json() == {"items": []}
    assert await _count(session_factory, FavouriteActivity, uuid.UUID(make_regular_user().id)) == 1


@pytest.mark.asyncio
async def test_more_than_twelve_or_duplicates_are_422(client, db_session, as_user, session_factory):
    activities = [await _activity(db_session, f"A{i}") for i in range(13)]
    as_user()
    twelve = [str(x.id) for x in activities[:12]]
    assert (await client.put(PATH, json={"activity_ids": twelve})).status_code == 200

    too_many = await client.put(PATH, json={"activity_ids": [str(x.id) for x in activities]})
    assert too_many.status_code == 422 and too_many.json()["error"]["code"] == "validation_error"
    twice = await client.put(PATH, json={"activity_ids": [twelve[0], twelve[0]]})
    assert twice.status_code == 422 and twice.json()["error"]["code"] == "validation_error"
    for body in ({}, {"activity_ids": ["not-a-uuid"]}, {"activity_ids": None}, {"activity_ids": [], "extra": 1}):
        assert (await client.put(PATH, json=body)).status_code == 422, body
    # Nothing changed
    assert _ids(await client.get(PATH)) == twelve


@pytest.mark.asyncio
async def test_unknown_and_inactive_activities_are_the_same_422(client, db_session, as_user, session_factory):
    listed, inactive = await _activity(db_session, "Listed"), await _activity(db_session, "Gone")
    await _set_active(session_factory, inactive, False)
    as_user()
    await client.put(PATH, json={"activity_ids": [str(listed.id)]})

    answers = []
    for bad in (uuid.uuid4(), inactive.id):
        response = await client.put(PATH, json={"activity_ids": [str(listed.id), str(bad)]})
        assert response.status_code == 422
        answers.append(response.json())
    assert answers[0] == answers[1]
    assert answers[0]["error"]["code"] == "unknown_activity"
    assert _ids(await client.get(PATH)) == [str(listed.id)]


@pytest.mark.asyncio
async def test_an_inactive_favourite_is_hidden_kept_and_back_when_reactivated(client, db_session, as_user, session_factory):
    a, b, c = [await _activity(db_session, name) for name in ("Bike", "Bottle", "Bus")]
    as_user()
    await client.put(PATH, json={"activity_ids": [str(a.id), str(b.id)]})
    await _set_active(session_factory, a, False)
    assert _ids(await client.get(PATH)) == [str(b.id)]

    # The app sends what it sees (plus a new one): the hidden one stays, after them.
    assert _ids(await client.put(PATH, json={"activity_ids": [str(c.id), str(b.id)]})) == [str(c.id), str(b.id)]
    await _set_active(session_factory, a, True)
    assert _ids(await client.get(PATH)) == [str(c.id), str(b.id), str(a.id)]


@pytest.mark.asyncio
async def test_hidden_favourites_never_push_the_list_past_twelve(client, db_session, as_user, session_factory):
    activities = [await _activity(db_session, f"A{i}") for i in range(14)]
    as_user()
    await client.put(PATH, json={"activity_ids": [str(x.id) for x in activities[:2]]})
    for hidden in activities[:2]:
        await _set_active(session_factory, hidden, False)
    await client.put(PATH, json={"activity_ids": [str(x.id) for x in activities[2:13]]})  # 11 + room for 1
    for hidden in activities[:2]:
        await _set_active(session_factory, hidden, True)
    shown = _ids(await client.get(PATH))
    assert len(shown) == 12 and shown[-1] == str(activities[0].id)


@pytest.mark.asyncio
async def test_a_favourite_keeps_the_day_it_became_one(client, db_session, as_user, session_factory):
    a, b = await _activity(db_session, "Bike"), await _activity(db_session, "Bus")
    as_user()
    await client.put(PATH, json={"activity_ids": [str(a.id)]})
    first = (await client.get("/activities/my/export")).json()["favourites"][0]["created_at"]
    await client.put(PATH, json={"activity_ids": [str(b.id), str(a.id)]})
    favourites = (await client.get("/activities/my/export")).json()["favourites"]
    assert [f["activity_id"] for f in favourites] == [str(b.id), str(a.id)]
    assert favourites[1]["created_at"] == first


@pytest.mark.asyncio
async def test_favourites_need_a_login(client):
    assert (await client.get(PATH)).status_code == 401
    assert (await client.put(PATH, json={"activity_ids": []})).status_code == 401


@pytest.mark.asyncio
async def test_deleting_an_activity_removes_it_from_favourites(client, db_session, as_user, session_factory):
    a, b = await _activity(db_session, "Bike"), await _activity(db_session, "Bus")
    as_user()
    await client.put(PATH, json={"activity_ids": [str(a.id), str(b.id)]})
    as_user(make_admin_user())
    assert (await client.delete(f"/activities/{a.id}")).status_code == 204
    as_user()
    assert _ids(await client.get(PATH)) == [str(b.id)]
    async with session_factory() as session:
        assert await session.scalar(
            select(func.count()).select_from(FavouriteActivity).where(FavouriteActivity.activity_id == a.id)  # pylint: disable=not-callable
        ) == 0


@pytest.mark.asyncio
async def test_the_export_lists_every_favourite_hidden_ones_too(client, db_session, as_user, session_factory):
    a, b = await _activity(db_session, "Bike"), await _activity(db_session, "Bus")
    as_user()
    await client.put(PATH, json={"activity_ids": [str(a.id), str(b.id)]})
    await _set_active(session_factory, b, False)
    favourites = (await client.get("/activities/my/export")).json()["favourites"]
    assert [(f["activity_id"], f["activity_title"], f["position"]) for f in favourites] == [
        (str(a.id), a.title, 0),
        (str(b.id), b.title, 1),
    ]
    assert all(f["created_at"] for f in favourites)


@pytest.mark.asyncio
async def test_account_deletion_removes_the_persons_favourites_only(client, db_session, as_user, session_factory):
    a = await _activity(db_session)
    me = uuid.UUID(make_regular_user().id)
    other = AuthenticatedUser(id=str(uuid.uuid4()), email="o@example.com", roles=[UserRole.USER])
    as_user(other)
    await client.put(PATH, json={"activity_ids": [str(a.id)]})
    as_user()
    await client.put(PATH, json={"activity_ids": [str(a.id)]})

    response = await client.delete(f"/internal/users/{me}", headers={"X-Internal-Secret": SECRET})
    assert response.status_code == 204
    assert await _count(session_factory, FavouriteActivity, me) == 0
    assert await _count(session_factory, FavouriteActivity, uuid.UUID(other.id)) == 1


@pytest.mark.asyncio
async def test_two_puts_at_once_never_fail_and_one_list_wins(client, db_session, as_user, monkeypatch):
    """Both would delete, then insert the same keys; without the per-person lock the second
    fails on the primary key (a 500)."""
    activities = [await _activity(db_session, f"A{i}") for i in range(4)]
    as_user()
    await client.put(PATH, json={"activity_ids": [str(x.id) for x in activities]})

    real = favourites_routes._favourites  # pylint: disable=protected-access

    async def slow(session, user_id):
        await asyncio.sleep(0.3)  # inserted, not committed yet
        return await real(session, user_id)

    monkeypatch.setattr(favourites_routes, "_favourites", slow)
    lists = [[str(x.id) for x in activities[:3]], [str(x.id) for x in reversed(activities[1:])]]
    responses = await asyncio.gather(*(client.put(PATH, json={"activity_ids": ids}) for ids in lists))
    assert [r.status_code for r in responses] == [200, 200], [r.text for r in responses]
    monkeypatch.setattr(favourites_routes, "_favourites", real)
    assert _ids(await client.get(PATH)) in lists
