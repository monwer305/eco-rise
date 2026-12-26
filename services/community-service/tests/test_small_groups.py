"""Amounts need at least three people behind them, and hidden ones can't be worked out (ADR 0016)."""

from __future__ import annotations

import datetime as dt
import random
import uuid

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config_utils import ConfigMapper, Settings
from app.core.security import get_token_payload
from app.models import ActivityDailyPerson, ActivityDailyTotal, utcnow
from app.services.community import Period, together, together_by_activity
from app.services.small_groups import LOGS, Behind, shown_amounts
from eco_common.enums import IMPACT_METRICS
from tests.test_community import _as, _event
from tests.test_leaderboard_endpoints import INTERNAL_SECRET

A, B, C, D = (uuid.UUID(int=n) for n in range(1, 5))
PEOPLE = [uuid.uuid4() for _ in range(9)]


def _log(client: TestClient, activity: uuid.UUID, people: list[uuid.UUID], **impact: float) -> None:
    for person in people:
        _event(client, person, activity, impact=impact)


def _items(client: TestClient, **params) -> dict[str, dict]:
    page = client.get("/community/activities", params={"limit": 200, **params}).json()
    return {i["activity_id"]: i for i in page["items"]}


def _hidden(client: TestClient, **params) -> set[uuid.UUID]:
    return {uuid.UUID(a) for a, i in _items(client, **params).items() if not i["amounts_shown"]}


@pytest.mark.parametrize("people", [0, 1, 2, 3])
@pytest.mark.parametrize("viewer", [None, "in it", "outside"])
def test_amounts_need_three_people_and_the_count_never_does(client: TestClient, people: int, viewer: str | None) -> None:
    _log(client, A, PEOPLE[:people] * 2, co2_kg=1.5)
    did_it = viewer == "in it" and people > 0
    me = PEOPLE[0] if did_it else uuid.uuid4()
    _as(client, me if viewer else None)
    one = client.get(f"/community/activities/{A}").json()
    total = client.get("/community/impact").json()
    logs, impact = (6, {"co2_kg": 9.0}) if people == 3 else (people, {})
    for body in (one, total):
        assert (body["people"], body["amounts_shown"]) == (people, people == 3)
        assert (body["logs"], body["impact"]) == (logs, impact)
    assert one["others"] == (None if viewer is None else people - did_it)
    mine = 2 if did_it else 0
    others = (6 - mine, {"co2_kg": 9 - 1.5 * mine}) if viewer and people == 3 else (None, None)
    assert (one["others_logs"], one["others_impact"]) == others


def test_a_metric_of_one_person_is_left_out_of_the_total(client: TestClient) -> None:
    _log(client, A, PEOPLE[:5], co2_kg=1)
    _log(client, A, PEOPLE[:5])
    _event(client, PEOPLE[0], B, impact={"trees": 4})
    _log(client, C, PEOPLE[1:4])
    total = client.get("/community/impact").json()
    assert total["amounts_shown"] and total["logs"] == 14 and total["impact"] == {"co2_kg": 5.0}


@pytest.mark.asyncio
async def test_a_visible_activity_leaves_out_a_metric_of_too_few(client: TestClient, session_factory) -> None:
    """Three people did it, but it only had water on a day one of them did it."""
    today = utcnow().date()
    async with session_factory() as session:
        for days, people, water in ((0, PEOPLE[:3], 0), (1, PEOPLE[:1], 7)):
            day = today - dt.timedelta(days=days)
            session.add(ActivityDailyTotal(day=day, activity_id=A, logs=len(people), co2_kg=2, water_l=water))
            session.add_all(ActivityDailyPerson(day=day, activity_id=A, user_id=p) for p in people)
        await session.commit()
    _as(client, PEOPLE[1])
    one = client.get(f"/community/activities/{A}", params={"period": "all"}).json()
    assert (one["amounts_shown"], one["logs"], one["impact"]) == (True, 4, {"co2_kg": 4.0})
    assert one["others_impact"] == {"co2_kg": 4.0}  # no water here either
    assert client.get("/community/impact", params={"period": "all"}).json()["impact"] == {"co2_kg": 4.0}


def test_the_smallest_visible_activity_hides_what_the_rest_would_give_away(client: TestClient) -> None:
    _log(client, A, PEOPLE[:2])
    _log(client, B, PEOPLE[:4])
    _log(client, C, PEOPLE[:3])
    _log(client, D, PEOPLE[:3])
    assert _hidden(client) == {A, C}  # C before D: the same number of people, then the id
    _event(client, PEOPLE[5], uuid.UUID(int=9))  # a third person among the hidden ones: C can show
    assert _hidden(client) == {A, uuid.UUID(int=9)}


def test_the_rest_is_checked_for_each_metric(client: TestClient) -> None:
    _log(client, A, PEOPLE[:2], trees=1)
    _log(client, B, PEOPLE[2:3])  # three people behind the hidden logs, two behind the trees
    _log(client, C, PEOPLE[:3], co2_kg=1)
    _log(client, D, PEOPLE[:5], trees=1)
    assert _hidden(client) == {A, B, D}


def test_the_same_are_hidden_on_every_page_route_and_for_everyone(client: TestClient) -> None:
    _log(client, A, PEOPLE[:1] * 3)
    _log(client, B, PEOPLE[:3])
    _log(client, C, PEOPLE[:4])
    client.app.dependency_overrides[get_token_payload] = lambda: {"sub": str(PEOPLE[0]), "roles": ["user"]}
    for viewer in (None, PEOPLE[0], uuid.uuid4()):
        _as(client, viewer)
        assert _hidden(client) == {A, B}
        for offset, activity in enumerate((C, B, A)):
            listed = _items(client, limit=1, offset=offset)[str(activity)]
            one = client.get(f"/community/activities/{activity}").json()
            for body in (listed, one):
                assert body["amounts_shown"] is (activity == C)
                assert body["logs"] == body["people"]
    for call in (client.post, client.delete):
        body = call(f"/community/activities/{B}/cheers").json()
        assert (body["amounts_shown"], body["others"], body["others_logs"]) == (False, 2, None)


def test_the_order_says_nothing_about_hidden_logs(client: TestClient) -> None:
    _log(client, A, PEOPLE[:1])
    _log(client, B, PEOPLE[1:2] * 5)
    assert list(_items(client)) == [str(A), str(B)]


def test_only_the_people_of_the_period_count(client: TestClient) -> None:
    _log(client, A, PEOPLE[:2])
    _event(client, PEOPLE[2], A, occurred_at=utcnow() - dt.timedelta(days=40))
    assert _hidden(client, period="month") == {A}
    assert _hidden(client, period="all") == set()


def test_a_deleted_person_still_counts(client: TestClient) -> None:
    _log(client, A, PEOPLE[:3], co2_kg=2)
    before = client.get("/community/impact").json()
    gone = client.delete(f"/internal/users/{PEOPLE[0]}", headers={"X-Internal-Secret": INTERNAL_SECRET})
    assert gone.status_code < 300
    assert client.get("/community/impact").json() == before and before["amounts_shown"]
    assert _hidden(client) == set()


def test_the_setting_cannot_switch_it_off() -> None:
    with pytest.raises(ValidationError):
        Settings(**{**ConfigMapper.get().model_dump(), "COMMUNITY_MIN_PEOPLE": 2})


@pytest.mark.parametrize("floor", [3, 5])
def test_total_minus_visible_is_never_from_fewer_than_the_floor(floor: int) -> None:
    rng = random.Random(60)
    amounts = (LOGS, *IMPACT_METRICS)
    for _ in range(3000):
        who = {}  # activity -> amount -> the people behind it
        for n in range(rng.randint(1, 7)):
            did_it = set(rng.sample(PEOPLE, rng.randint(1, rng.choice([2, 4, 9]))))
            who[uuid.UUID(int=n)] = {LOGS: did_it} | {
                m: set(rng.sample(sorted(did_it), rng.randint(1, len(did_it)))) for m in IMPACT_METRICS if rng.random() < 0.4
            }
        shown = shown_amounts(
            {a: {m: Behind(len(p), frozenset(p if len(p) < floor else ())) for m, p in has.items()} for a, has in who.items()},
            floor,
        )
        for amount in amounts:
            having = {a: has[amount] for a, has in who.items() if amount in has}
            hidden = [p for a, p in having.items() if amount not in shown[a]]
            assert all(len(p) >= floor for a, p in having.items() if amount in shown[a])
            total_shown = len(set().union(*having.values())) >= floor
            if hidden and total_shown:
                assert len(set().union(*hidden)) >= floor
            if not total_shown:
                assert len(hidden) == len(having)


@pytest.mark.asyncio
@pytest.mark.parametrize("seed", range(20))
async def test_in_the_database_total_minus_visible_is_nothing_or_from_three_people(session_factory, seed: int) -> None:
    rng, today = random.Random(seed), utcnow().date()
    done = []  # (day, activity, people, amounts); everyone of a day contributed to all it has
    for days, n in ((d, n) for d in range(4) for n in range(6) if rng.random() < 0.5):
        people = rng.sample(PEOPLE, rng.randint(1, rng.choice([1, 2, 4])))
        amounts = {m: rng.randint(1, 50) for m in IMPACT_METRICS if rng.random() < 0.4}
        done.append((today - dt.timedelta(days=days), uuid.UUID(int=n), people, {LOGS: len(people) + rng.randint(0, 5), **amounts}))
    async with session_factory() as session:
        for day, activity, people, amounts in done:
            session.add(ActivityDailyTotal(day=day, activity_id=activity, **amounts))
            session.add_all(ActivityDailyPerson(day=day, activity_id=activity, user_id=p) for p in people)
        await session.commit()
        for period in Period:
            total = await together(session, period)
            items, _ = await together_by_activity(session, period, 200, 0)
            seen = {i.activity_id: {**i.impact, LOGS: i.logs} if i.amounts_shown else {} for i in items}
            public = {**total.impact, LOGS: total.logs} if total.amounts_shown else {}
            for amount in (LOGS, *IMPACT_METRICS):
                visible = sum(shown.get(amount, 0) for shown in seen.values())
                if amount not in public:
                    assert visible == 0
                    continue
                hidden = [
                    (people, amounts[amount]) for day, activity, people, amounts in done
                    if amount in amounts and (total.since is None or day >= total.since) and amount not in seen[activity]
                ]
                assert public[amount] - visible == sum(value for _, value in hidden)
                assert not hidden or len({p for people, _ in hidden for p in people}) >= 3
