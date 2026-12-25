"""Creating and cancelling a circle's shared challenge (ADR 0013)."""

from __future__ import annotations

import asyncio
import datetime as dt
import uuid

import httpx
import pytest
import respx
from sqlalchemy import func, select

from app.circles import membership, service
from app.circles.models import CircleChallenge, CircleChallengeTotal
from app.config_utils import ConfigMapper
from tests.test_circles_invites import ME, MEMBER, OWNER, outcome
from tests.test_circles_join import circle_locked
from tests.test_circles_membership import make_circle, member_ref, rows_of

BIKE = uuid.uuid4()
BODY = {"activity_id": str(BIKE), "target": 100, "days": 3}
TICK = dt.timedelta(microseconds=1)
END = dt.datetime(2026, 12, 28, 23, tzinfo=dt.UTC)  # of one created at circle_clock's time


@pytest.fixture
def catalogue(circles_as, circle_clock, monkeypatch):
    """An activity-service that knows one activity: BIKE."""
    monkeypatch.setattr(ConfigMapper.get(), "ACTIVITY_SERVICE_URL", "http://activities/")
    with respx.mock(assert_all_called=False) as router:
        bike = router.get(f"http://activities/activities/{BIKE}").respond(200, json={"title": "Bike to work", "is_active": True})
        router.get(url__startswith="http://activities/").respond(404)
        yield bike


@pytest.fixture
def create(circles_as, catalogue):
    async def post(circle_id, person=OWNER, **changes) -> httpx.Response:
        return await circles_as(person, "POST", f"/{circle_id}/challenges", BODY | changes)

    return post


pytestmark = pytest.mark.usefixtures("circles_on")


@pytest.mark.asyncio
async def test_one_at_a_time_from_the_next_midnight(create, circles_as, session_factory, circle_clock) -> None:
    circle_id, other = [await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1)]) for _ in range(2)]
    made = await create(circle_id)
    first = made.json()
    assert (made.status_code, first) == (201, {
        "id": first["id"], "activity_id": str(BIKE), "activity_title": "Bike to work", "activity_noun": None, "target": 100,
        "starts_on": "2026-12-26", "ends_on": "2026-12-28"})
    (row,) = await rows_of(session_factory, CircleChallenge)
    assert (row.starts_at, row.ends_at) == (END - dt.timedelta(days=3), END)
    circle_clock(END - TICK)
    assert outcome(await create(circle_id)) == (409, "challenge_running")

    async def cancel(challenge, circle=circle_id, person=OWNER) -> httpx.Response:
        return await circles_as(person, "DELETE", f"/{circle}/challenges/{challenge}")

    circle_clock(END)  # over: the next one can start, and it can't be cancelled any more
    second = (await create(circle_id)).json()
    assert second["starts_on"] == "2026-12-30"
    for gone in (first["id"], uuid.uuid4()):
        assert outcome(await cancel(gone)) == (404, "challenge_not_found")
    assert outcome(await cancel(second["id"], other)) == (404, "challenge_not_found")
    assert outcome(await cancel(second["id"], person=MEMBER)) == (403, "owner_only")
    assert outcome(await cancel(second["id"], person=ME)) == (404, "not_found")
    async with session_factory() as session:
        session.add(CircleChallengeTotal(challenge_id=uuid.UUID(second["id"]), added_on=END.date(), logs=1))
        await session.commit()
    assert (await cancel(second["id"])).status_code == 204
    assert [str(c.id) for c in await rows_of(session_factory, CircleChallenge)] == [first["id"]]  # deleted, not marked
    assert await rows_of(session_factory, CircleChallengeTotal) == []
    assert outcome(await cancel(second["id"])) == (404, "challenge_not_found")
    assert (await create(circle_id)).status_code == 201


@pytest.mark.asyncio
async def test_days_are_the_circles_own_when_clocks_change(create, session_factory, circle_clock) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0)])
    circle_clock(dt.datetime(2026, 3, 27, 12, tzinfo=dt.UTC))  # Berlin's clocks go forward on the 29th
    made = (await create(circle_id)).json()
    assert (made["starts_on"], made["ends_on"]) == ("2026-03-28", "2026-03-30")
    (row,) = await rows_of(session_factory, CircleChallenge)
    assert row.starts_at == dt.datetime(2026, 3, 27, 23, tzinfo=dt.UTC)
    assert row.ends_at - row.starts_at == dt.timedelta(hours=71)


@pytest.mark.asyncio
async def test_who_and_what_is_refused(create, session_factory, catalogue, monkeypatch) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1)])
    for target, days in ((1, 3), (100_000, 31)):  # the smallest and the largest
        assert (await create(await make_circle(session_factory, [(OWNER, 0)]), target=target, days=days)).status_code == 201
    assert outcome(await create(circle_id, MEMBER)) == (403, "owner_only")
    outside, unknown = await create(circle_id, ME), await create(uuid.uuid4(), ME)
    assert outcome(outside) == (404, "not_found") and outside.content == unknown.content
    for field, values in {"target": (0, 100_001, "5", 5.0, True, None), "days": (2, 32, "5", 5.0, True, None),
                          "activity_id": ("bike", None), "extra": (1,)}.items():
        for value in values:
            assert outcome(await create(circle_id, **{field: value})) == (422, "validation_error"), (field, value)
    assert catalogue.call_count == 2  # refused without asking
    assert outcome(await create(circle_id, activity_id=str(uuid.uuid4()))) == (422, "activity_unavailable")
    monkeypatch.setattr(ConfigMapper.get(), "ACTIVITY_SERVICE_URL", None)
    assert outcome(await create(circle_id)) == (503, "activities_unavailable")
    assert len(await rows_of(session_factory, CircleChallenge)) == 2


@pytest.mark.asyncio
async def test_ten_a_minute(create, circles_as, session_factory, catalogue) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0)])
    answers = [await create(circle_id) for _ in range(11)]
    assert [a.status_code for a in answers] == [201] + [409] * 9 + [429]
    assert outcome(answers[-1]) == (429, "rate_limited") and answers[-1].headers["Retry-After"] == "60"
    assert catalogue.call_count == 10  # refused before asking
    assert (await circles_as(OWNER, "POST", "/invites/preview", {"code": "X"})).status_code == 404  # counted apart


@pytest.mark.asyncio
async def test_two_at_once_make_one(create, session_factory) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0)])
    async with circle_locked(session_factory, circle_id, create(circle_id)) as (_, (first,)):
        others = [asyncio.ensure_future(create(circle_id)) for _ in range(3)]  # behind the first, on the owner's lock
    answers = [await first, *await asyncio.gather(*others)]
    assert sorted(a.status_code for a in answers) == [201, 409, 409, 409]


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["close", "handover", "midnight"])
async def test_what_changes_while_creating_waits(create, session_factory, circle_clock, change) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1)])
    successor = uuid.UUID(await member_ref(session_factory, circle_id, MEMBER))
    async with circle_locked(session_factory, circle_id, create(circle_id)) as (session, (creating,)):
        if change == "close":
            await service.close_circle(session, circle_id)
        elif change == "handover":
            await membership.leave(session, circle_id, OWNER, successor)
        else:
            circle_clock(END - dt.timedelta(days=3))
    answer = await asyncio.wait_for(creating, 10)
    if change == "midnight":
        assert answer.json()["starts_on"] == "2026-12-27"
    else:
        assert outcome(answer) == (404, "not_found") and await rows_of(session_factory, CircleChallenge) == []


@pytest.mark.asyncio
async def test_the_noun_stays_as_it_was(create, circles_as, catalogue, session_factory, circle_clock) -> None:
    circle_id = await make_circle(session_factory, [(OWNER, 0), (MEMBER, 1)])
    ride = {"one": "bike ride", "many": "bike rides"}
    catalogue.respond(200, json={"title": "Bike to work", "is_active": True, "noun": ride})
    assert (await create(circle_id)).json()["activity_noun"] == ride
    circle_clock(END)
    # A noun that can't be used doesn't stop the next one
    catalogue.respond(200, json={"title": "Bike to work", "is_active": True, "noun": {"one": "trip"}})
    second = await create(circle_id)
    assert (second.status_code, second.json()["activity_noun"]) == (201, None)
    catalogue.respond(404)  # retired
    seen = (await circles_as(MEMBER, "GET", f"/{circle_id}")).json()
    assert (seen["challenge"]["activity_noun"], seen["previous_challenge"]["activity_noun"]) == (None, ride)
    async with session_factory() as session:  # SQL NULL, not a JSON null
        without = select(func.count()).select_from(CircleChallenge).where(CircleChallenge.activity_noun.is_(None))
        assert await session.scalar(without) == 1
