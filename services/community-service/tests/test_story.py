"""The weekly story (ADR 0015): GET /community/me/story."""

from __future__ import annotations

import asyncio
import datetime as dt
import uuid

import pytest
from fastapi.testclient import TestClient

from app import cache
from app.models import ActivityDailyCheer
from app.story import service
from tests.test_cache import FlakyRedis, connected  # noqa: F401 (fixture)
from tests.test_community import _event
from tests.test_user_data import _delete, _login

PEOPLE = [uuid.UUID(int=n + 1) for n in range(12)]
ME = PEOPLE[0]
BIKE, WALK, TREE, BUS = (uuid.UUID(int=n) for n in (101, 102, 103, 104))
MONDAY = dt.datetime(2026, 12, 14, tzinfo=dt.UTC)
SECOND, WEEK = dt.timedelta(seconds=1), dt.timedelta(days=7)
KEY = service.CACHE_KEY.format("2026-12-14")


@pytest.fixture(autouse=True)
def clock(monkeypatch):  # clock(now): when the story is asked for; the Tuesday after the week if not said
    monkeypatch.setattr(cache, "_memory_cache", {})

    at = lambda now: monkeypatch.setattr(service, "utcnow", lambda: now)  # noqa: E731
    at(dt.datetime(2026, 12, 22, tzinfo=dt.UTC))
    return at


@pytest.fixture
def redis(connected) -> FlakyRedis:  # noqa: F811
    connected(client := FlakyRedis())
    return client


@pytest.fixture
def add(client: TestClient):
    return lambda people, activity=BIKE, at=MONDAY, **impact: [
        _event(client, person, activity, impact=impact, occurred_at=at) for person in people]


@pytest.fixture
def get(client: TestClient):
    def _get(user: uuid.UUID = ME) -> dict:
        _login(client, user)
        return client.get("/community/me/story").raise_for_status().json()

    return _get


def test_the_whole_story(client, add, get):
    assert client.get("/community/me/story").status_code == 401
    add(PEOPLE, co2_kg=10)
    add(PEOPLE[:2], TREE, trees=1)
    add([ME], None, co2_kg=500)  # of no activity: in neither part
    assert (body := get()) == {
        "week": {"starts_on": "2026-12-14", "ends_on": "2026-12-20"},
        "together": {"people": 12, "logs": 14, "impact": {"co2_kg": 120.0},
                     "activities": [{"activity_id": str(BIKE), "people": 12}]},
        "shared_milestones": [{"metric": "co2_kg", "threshold": 100, "you_were_part": True}],
        "your_part": {"logs": 2, "activities": 2, "impact": {"co2_kg": 10.0, "trees": 1.0}, "cheers_received": None},
    }
    body["shared_milestones"][0]["you_were_part"] = False
    assert get(uuid.uuid4()) == {**body, "your_part": None}  # someone without logs: the rest is the same


def test_under_ten_people_in_the_week_there_is_no_together(add, get, redis):
    add(PEOPLE[:9] * 2, trees=1)
    assert get()["together"] is None and redis.kept[KEY] == '{"together": null}'
    add(PEOPLE[9:10], trees=1)
    redis.kept.clear()
    assert get()["together"] == {
        "people": 10, "logs": 19, "impact": {"trees": 19.0}, "activities": [{"activity_id": str(BIKE), "people": 10}]}


def test_the_floor_holds_per_metric_and_activity_and_in_the_cache(add, get, redis):
    add(PEOPLE[:10], BIKE, co2_kg=1, water_l=0)
    add(PEOPLE[:9], WALK, trees=7)
    add(PEOPLE[2:12], BUS, waste_kg=0.1)
    assert get()["together"] == {
        "people": 12, "logs": 29, "impact": {"co2_kg": 10.0, "waste_kg": 1.0},
        "activities": [{"activity_id": str(BIKE), "people": 10}, {"activity_id": str(BUS), "people": 10}]}
    assert not [text for text in [str(WALK), "trees", "water_l", "your", *map(str, PEOPLE)] if text in redis.kept[KEY]] and 300 in redis.ttl
    add(PEOPLE, WALK)
    add(PEOPLE[:11], TREE)
    redis.kept.clear()  # four now: the three with the most people, then by id
    assert [a["activity_id"] for a in get()["together"]["activities"]] == [str(WALK), str(TREE), str(BIKE)]


@pytest.mark.parametrize(("now", "starts_on"), [
    ((2026, 12, 20, 23, 59, 59), "2026-12-07"), ((2026, 12, 21, 0, 0), "2026-12-07"),
    ((2026, 12, 21, 0, 59, 59), "2026-12-07"), ((2026, 12, 21, 1, 0), "2026-12-14"),
    ((2027, 1, 4, 0, 59), "2026-12-21"), ((2027, 1, 4, 1, 0), "2026-12-28"),
])
def test_it_switches_on_monday_at_one(clock, get, now, starts_on):
    clock(dt.datetime(*now, tzinfo=dt.UTC))
    assert get()["week"]["starts_on"] == starts_on


@pytest.mark.parametrize("monday", [MONDAY, dt.datetime(2025, 12, 29, tzinfo=dt.UTC)])  # and over New Year
def test_both_parts_count_from_monday_to_the_last_second_of_sunday(clock, add, get, monday):
    clock(monday + WEEK + 3600 * SECOND)
    for at in (monday - SECOND, monday, monday + WEEK - SECOND, monday + WEEK):
        add(PEOPLE, at=at)
    assert (get()["together"]["logs"], get()["your_part"]["logs"]) == (24, 2)


def test_cheers_by_others_that_week(client, add, get, session_factory):
    add(PEOPLE[:2])
    add([ME], at=MONDAY + WEEK)
    add([PEOPLE[1]], WALK)

    async def cheer() -> None:
        async with session_factory.begin() as session:
            session.add_all(
                ActivityDailyCheer(day=dt.date(2026, 12, day), activity_id=activity, user_id=PEOPLE[who])
                for who, activity, day in ((0, BIKE, 14), (2, BIKE, 14), (3, BIKE, 14), (2, WALK, 14), (2, BIKE, 21)))

    client.portal.call(cheer)
    # Not my own, for a walk I didn't log, or the next week's
    assert get()["your_part"] == {"logs": 1, "activities": 1, "impact": {}, "cheers_received": 2}


def test_only_milestones_reached_in_the_week(add, get):
    for day, metric in ((-1, "co2_kg"), (0, "trees"), (6, "waste_kg"), (7, "water_l")):
        add([ME], at=MONDAY + dt.timedelta(days=day), **{metric: 10_000 if metric == "water_l" else 100})
    assert [m["metric"] for m in get()["shared_milestones"]] == ["waste_kg", "trees"]


@pytest.mark.asyncio
@pytest.mark.parametrize("fails", [False, True])
async def test_requests_during_a_count_share_it(monkeypatch, session_factory, fails):
    release, counts, sessions = asyncio.Event(), [], []

    async def count(session, _week):
        counts.append(session)
        await release.wait()
        if fails:
            raise RuntimeError("count failed")
    async def ask():
        async with session_factory() as session:
            sessions.append(session)
            return await service.weekly_story(session, ME)
    monkeypatch.setattr(service, "_count_together", count)
    asked = [asyncio.create_task(ask()) for _ in range(20)]
    await asyncio.sleep(0.05)
    # None of theirs is used for the count, or holds a connection while it waits
    assert len(counts) == 1 and not any(s is counts[0] or s.in_transaction() for s in sessions)
    release.set(), asked[0].cancel()  # the one that started it
    first, *others = await asyncio.gather(*asked, return_exceptions=True)
    assert isinstance(first, asyncio.CancelledError) and service._counting == {}
    assert all(isinstance(other, RuntimeError if fails else service.Story) for other in others)
    cache._memory_cache.clear()
    await asyncio.gather(ask(), return_exceptions=True)
    assert len(counts) == 2  # one for all of them, and the next one counts again


def test_a_count_that_hangs_is_given_up(client, add, get, monkeypatch):
    async def hang(*_) -> None:
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            await asyncio.sleep(3600)  # as psycopg does on a dead connection

    add(PEOPLE)
    with monkeypatch.context() as hung:
        hung.setattr(service, "_count_together", hang)
        hung.setattr(service, "COUNT_TIMEOUT_SECONDS", 0.05)
        _login(client, ME)
        for _ in range(2):  # the second doesn't wait for the first one's count
            response = client.get("/community/me/story")
            assert (response.status_code, response.json()["error"]["code"]) == (503, "service_unavailable")
            assert service._counting == {}
    assert get()["together"]["people"] == 12


def test_a_deleted_person_still_counts(client, add, get):
    add(PEOPLE[:10], trees=1)
    before = get()
    assert _delete(client, ME).status_code == 204
    cache._memory_cache.clear()
    assert get() == {**before, "your_part": None} and not any(str(person) in str(before) for person in PEOPLE)


@pytest.mark.parametrize("junk", ["[1", "[]", "{}", '{"together": 5}',
                                  '{"together": {"people": 3, "logs": 3, "impact": {}, "activities": []}}'])
def test_together_is_kept_your_part_never_and_redis_may_fail(add, get, redis, junk):
    redis.kept[KEY] = junk  # counted again
    add(PEOPLE)
    assert get()["together"]["logs"] == 12
    add([ME])  # after it was kept
    assert (get()["together"]["logs"], get()["your_part"]["logs"]) == (12, 2)
    redis.down = True
    assert get()["together"]["logs"] == 13
