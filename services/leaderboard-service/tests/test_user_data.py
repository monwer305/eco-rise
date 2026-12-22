"""A person's data: export (GET /leaderboard/me/export) and deletion (DELETE /internal/users/{id})."""

from __future__ import annotations

import asyncio
import json
import datetime as dt
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.routes.admin import require_super_admin
from app.core.security import get_optional_token_payload, get_token_payload
from app.models import (
    ActivityDailyCheer,
    ActivityDailyPerson,
    ActivityDailyTotal,
    DeletedUser,
    LeaderboardSnapshot,
    ScoreEvent,
    UserScore,
)
from app.workers import rabbitmq
from tests.test_community import _event
from tests.test_leaderboard_endpoints import INTERNAL_SECRET

BIKE = uuid.uuid4()
TREES = uuid.uuid4()


def _login(client: TestClient, user: uuid.UUID | None) -> None:
    overrides = client.app.dependency_overrides
    if user is None:
        overrides.pop(get_token_payload, None)
        overrides.pop(get_optional_token_payload, None)
        return
    payload = {"sub": str(user), "roles": ["user"], "type": "access"}
    overrides[get_token_payload] = lambda: payload
    overrides[get_optional_token_payload] = lambda: payload


def _delete(client: TestClient, user: uuid.UUID, secret: str | None = INTERNAL_SECRET):
    headers = {"X-Internal-Secret": secret} if secret is not None else {}
    return client.delete(f"/internal/users/{user}", headers=headers)


def _rows(session_factory, model, **where) -> list:
    async def run():
        async with session_factory() as session:
            query = select(model)
            for column, value in where.items():
                query = query.where(getattr(model, column) == value)
            return list((await session.scalars(query)).all())

    return asyncio.run(run())


def _yesterday() -> dt.datetime:
    return dt.datetime.now(dt.UTC) - dt.timedelta(days=1)


def _setup(client: TestClient) -> tuple[uuid.UUID, uuid.UUID]:
    me, other = uuid.uuid4(), uuid.uuid4()
    _event(client, me, BIKE, points=10, impact={"co2_kg": 2.0}, occurred_at=_yesterday())
    _event(client, me, BIKE, points=5, impact={"co2_kg": 1.0})
    _event(client, me, TREES, points=20, impact={"trees": 1})
    _event(client, other, BIKE, points=7, impact={"co2_kg": 4.0})
    _login(client, me)
    assert client.post(f"/community/activities/{BIKE}/cheers").status_code == 200
    _login(client, other)
    assert client.post(f"/community/activities/{BIKE}/cheers").status_code == 200
    _login(client, None)
    return me, other


# --- export ---


def test_export_has_score_events_days_and_cheers(client: TestClient) -> None:
    me, other = _setup(client)
    _login(client, me)
    response = client.get("/leaderboard/me/export")
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["user_id"] == str(me)
    assert body["score"]["total_points"] == 35 and body["score"]["monthly_period"]
    assert sorted(e["points"] for e in body["score_events"]) == [5, 10, 20]
    assert {e["activity_id"] for e in body["score_events"]} == {str(BIKE), str(TREES)}
    assert all(e["event_id"] and e["occurred_at"] and e["received_at"] for e in body["score_events"])
    today = dt.datetime.now(dt.UTC).date()
    assert sorted((d["day"], d["activity_id"]) for d in body["counted_in"]) == sorted(
        [
            (_yesterday().date().isoformat(), str(BIKE)),
            (today.isoformat(), str(BIKE)),
            (today.isoformat(), str(TREES)),
        ]
    )
    assert [(c["day"], c["activity_id"]) for c in body["cheers"]] == [(today.isoformat(), str(BIKE))]
    assert str(other) not in response.text


def test_export_of_someone_new_is_empty(client: TestClient) -> None:
    _login(client, uuid.uuid4())
    body = client.get("/leaderboard/me/export").json()
    assert body["score"] is None
    assert (body["score_events"], body["counted_in"], body["cheers"]) == ([], [], [])


def test_export_needs_a_login(client: TestClient) -> None:
    _login(client, None)
    assert client.get("/leaderboard/me/export").status_code == 401


# --- deletion ---


def _people(client: TestClient, activity: uuid.UUID, period: str) -> int:
    return client.get(f"/community/activities/{activity}", params={"period": period}).json()["people"]


def test_deletion_removes_the_person_but_keeps_the_shared_numbers(
    client: TestClient, session_factory, everyone_public
) -> None:
    me, other = _setup(client)
    totals_before = sorted(
        (t.day, t.activity_id, t.logs, t.co2_kg, t.trees) for t in _rows(session_factory, ActivityDailyTotal)
    )
    people_before = {p: _people(client, BIKE, p) for p in ("today", "week", "month", "all")}
    everyone_before = client.get("/community/impact", params={"period": "all"}).json()
    assert people_before["all"] == 2
    # The board is cached with them on it.
    assert str(me) in client.get("/leaderboard/global").text

    response = _delete(client, me)
    assert response.status_code == 204, response.text

    assert _rows(session_factory, UserScore, user_id=me) == []
    assert _rows(session_factory, ScoreEvent, user_id=me) == []
    assert _rows(session_factory, ActivityDailyCheer, user_id=me) == []
    assert _rows(session_factory, ActivityDailyPerson, user_id=me) == []
    # Their days are now one stand-in, the same on every row, linked to nobody.
    people = _rows(session_factory, ActivityDailyPerson)
    stand_ins = {p.user_id for p in people} - {other}
    assert len(stand_ins) == 1 and me not in stand_ins
    assert len([p for p in people if p.user_id in stand_ins]) == 3
    # Their score events stay (so their ids still dedupe a redelivery), under the same stand-in.
    assert {e.user_id for e in _rows(session_factory, ScoreEvent)} == stand_ins | {other}
    assert len(_rows(session_factory, ScoreEvent)) == 4
    assert [d.user_id for d in _rows(session_factory, DeletedUser)] == [me]

    # "N people did this" and the totals are unchanged; their cheer is gone.
    assert {p: _people(client, BIKE, p) for p in ("today", "week", "month", "all")} == people_before
    everyone_after = client.get("/community/impact", params={"period": "all"}).json()
    assert (everyone_after["people"], everyone_after["logs"], everyone_after["impact"]) == (
        everyone_before["people"],
        everyone_before["logs"],
        everyone_before["impact"],
    )
    assert everyone_after["cheers"] == everyone_before["cheers"] - 1
    assert (
        sorted((t.day, t.activity_id, t.logs, t.co2_kg, t.trees) for t in _rows(session_factory, ActivityDailyTotal))
        == totals_before
    )

    # Off the board at once (the cache was cleared); the other person is still there.
    board = client.get("/leaderboard/global").json()
    assert [item["user_id"] for item in board["items"]] == [str(other)]
    _login(client, me)
    assert client.get("/leaderboard/me").json()["total_points"] == 0
    assert client.get("/leaderboard/me/export").json()["score_events"] == []


def test_deletion_is_idempotent(client: TestClient, session_factory) -> None:
    me, _ = _setup(client)
    assert _delete(client, me).status_code == 204
    stand_ins = {p.user_id for p in _rows(session_factory, ActivityDailyPerson)}
    assert _delete(client, me).status_code == 204
    assert {p.user_id for p in _rows(session_factory, ActivityDailyPerson)} == stand_ins
    assert _delete(client, uuid.uuid4()).status_code == 204


def test_each_deleted_account_gets_its_own_stand_in(client: TestClient, session_factory) -> None:
    alice, bob = uuid.uuid4(), uuid.uuid4()
    _event(client, alice, BIKE)
    _event(client, bob, BIKE)
    _delete(client, alice)
    _delete(client, bob)
    assert len({p.user_id for p in _rows(session_factory, ActivityDailyPerson)}) == 2
    assert _people(client, BIKE, "today") == 2


def test_deletion_needs_the_internal_secret(client: TestClient, session_factory, monkeypatch) -> None:
    me, _ = _setup(client)
    assert _delete(client, me, secret=None).status_code == 401
    refused = _delete(client, me, secret="wrong")
    assert refused.status_code == 401 and refused.json()["error"]["code"] == "unauthorized"

    from app.config_utils import ConfigMapper

    monkeypatch.setattr(ConfigMapper.get(), "INTERNAL_SECRET", "")  # unset: refused, never open
    assert _delete(client, me, secret="").status_code == 401
    assert len(_rows(session_factory, ScoreEvent, user_id=me)) == 3



def _totals(session_factory) -> list:
    return sorted((t.day, t.activity_id, t.logs, t.co2_kg, t.trees) for t in _rows(session_factory, ActivityDailyTotal))


def test_a_new_event_for_a_deleted_person_is_ignored(client: TestClient, session_factory) -> None:
    me, _ = _setup(client)
    _delete(client, me)
    totals = _totals(session_factory)
    people = len(_rows(session_factory, ActivityDailyPerson))

    late = _event(client, me, BIKE, points=50, impact={"co2_kg": 9.0}, expected_status=200)
    assert late["applied"] is False and late["new_total_points"] == 0

    assert _totals(session_factory) == totals
    assert len(_rows(session_factory, ActivityDailyPerson)) == people
    assert _rows(session_factory, ActivityDailyPerson, user_id=me) == []
    assert _rows(session_factory, ScoreEvent, user_id=me) == []
    assert _rows(session_factory, UserScore, user_id=me) == []


def test_replaying_an_applied_event_after_deletion_changes_nothing(client: TestClient, session_factory) -> None:
    me, event_id = uuid.uuid4(), uuid.uuid4()
    _event(client, me, BIKE, points=10, impact={"co2_kg": 2.0}, event_id=event_id)
    _delete(client, me)
    totals = _totals(session_factory)

    replay = _event(client, me, BIKE, points=10, impact={"co2_kg": 2.0}, event_id=event_id, expected_status=200)
    assert replay["applied"] is False
    assert _totals(session_factory) == totals
    assert _rows(session_factory, ActivityDailyPerson, user_id=me) == []
    assert _rows(session_factory, UserScore, user_id=me) == []
    assert len(_rows(session_factory, ScoreEvent)) == 1


def test_the_consumer_acks_and_drops_events_for_a_deleted_person(client: TestClient, session_factory) -> None:
    me = uuid.uuid4()
    _delete(client, me)

    class Message:
        body = json.dumps({"event_id": str(uuid.uuid4()), "user_id": str(me), "points": 5,
                           "activity_id": str(BIKE)}).encode()
        message_id = None
        redelivered = False

        def __init__(self) -> None:
            self.outcome: str | None = None

        async def ack(self) -> None:
            self.outcome = "ack"

        async def nack(self, requeue: bool) -> None:
            self.outcome = f"nack:{requeue}"

        async def reject(self, requeue: bool) -> None:
            self.outcome = f"reject:{requeue}"

    message = Message()
    asyncio.run(rabbitmq._handle_message(message))
    assert message.outcome == "ack"
    assert _rows(session_factory, ScoreEvent) == [] and _rows(session_factory, ActivityDailyTotal) == []


def test_a_deleted_person_cant_cheer(client: TestClient, session_factory) -> None:
    me, other = uuid.uuid4(), uuid.uuid4()
    _event(client, other, BIKE)
    _delete(client, me)
    _login(client, me)  # their access token still verifies here until it expires
    for method in ("POST", "DELETE"):
        refused = client.request(method, f"/community/activities/{BIKE}/cheers")
        assert refused.status_code == 401 and refused.json()["error"]["code"] == "unauthorized"
    assert _rows(session_factory, ActivityDailyCheer) == []
    # And their export finds nothing.
    body = client.get("/leaderboard/me/export").json()
    assert body["score"] is None
    assert (body["score_events"], body["counted_in"], body["cheers"], body["leaderboard_snapshots"]) == ([], [], [], [])


def test_snapshots_are_exported_then_unlinked(client: TestClient, session_factory) -> None:
    me, other = uuid.uuid4(), uuid.uuid4()
    _event(client, me, BIKE, points=30)
    _event(client, other, BIKE, points=10)
    client.app.dependency_overrides[require_super_admin] = lambda: {"sub": str(uuid.uuid4())}
    assert client.post("/admin/leaderboard/recalculate").status_code == 200
    client.app.dependency_overrides.pop(require_super_admin, None)

    _login(client, me)
    exported = client.get("/leaderboard/me/export").json()["leaderboard_snapshots"]
    assert sorted(e["snapshot_type"] for e in exported) == ["global", "monthly"]
    assert all((e["rank"], e["total_points"]) == (1, 30) for e in exported)
    _login(client, None)

    assert _delete(client, me).status_code == 204
    snapshots = _rows(session_factory, LeaderboardSnapshot)
    assert len(snapshots) == 2
    stand_in = _rows(session_factory, ActivityDailyPerson)
    stand_in_ids = {str(p.user_id) for p in stand_in} - {str(other)}
    for snapshot in snapshots:
        ids = [entry["user_id"] for entry in snapshot.data]
        assert str(me) not in ids and str(other) in ids
        assert set(ids) - {str(other)} == stand_in_ids  # the same stand-in as everywhere else
        assert [entry["total_points"] for entry in snapshot.data] == [30, 10]  # order and points kept
