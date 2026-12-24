"""Awards can't be lost: they go through the outbox and are retried until delivered."""

from __future__ import annotations

import json
import uuid
from datetime import timedelta

import pytest
from eco_common.contracts.events import ActivityLoggedV1Event
from eco_common.request_id import current_request_id
from fastapi import HTTPException
from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session as get_session_dep
from app.config_utils import ConfigMapper
from app.core.security import AuthenticatedUser, get_current_user
from app.models.activity import Activity
from app.models.award_outbox import AwardOutbox
from app.models.base import utcnow
from app.models.user_activity import UserActivity
from app.services import award_outbox, leaderboard_client, message_bus
from tests.conftest import make_admin_user, make_regular_user
from tests.test_activity_endpoints import _get_app, _session_override


class FlakyLeaderboard:
    """Fails while `down` is True, records every award it accepts."""

    def __init__(self, down: bool) -> None:
        self.down = down
        self.calls: list[tuple[str, int, str]] = []

    async def award_points(self, **kwargs) -> None:
        if self.down:
            raise HTTPException(status_code=503, detail="Leaderboard service unavailable")
        self.calls.append((kwargs["user_id"], kwargs["points"], kwargs["event_id"]))


async def _activity(db_session: AsyncSession, points: int = 30) -> Activity:
    activity = Activity(
        title=f"Outbox {uuid.uuid4().hex[:8]}",
        category="OTHER",
        points=points,
        created_by=uuid.UUID(make_admin_user().id),
        updated_by=uuid.UUID(make_admin_user().id),
    )
    db_session.add(activity)
    await db_session.commit()
    await db_session.refresh(activity)
    return activity


async def _log(client: AsyncClient, session_factory, activity: Activity, user: AuthenticatedUser):
    app = _get_app(client)

    async def override_user() -> AuthenticatedUser:
        return user

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_session_dep] = _session_override(session_factory)
    try:
        return await client.post("/activities/log", json={"activity_id": str(activity.id)})
    finally:
        app.dependency_overrides.clear()


async def _outbox(session_factory) -> list[AwardOutbox]:
    async with session_factory() as session:
        return list((await session.scalars(select(AwardOutbox))).all())


@pytest.mark.asyncio
async def test_award_is_delivered_right_away_and_leaves_the_outbox(
    client, db_session, session_factory, monkeypatch
):
    leaderboard = FlakyLeaderboard(down=False)
    monkeypatch.setattr(leaderboard_client, "get_leaderboard_client", lambda: leaderboard)
    user = make_regular_user()

    response = await _log(client, session_factory, await _activity(db_session), user)

    assert response.status_code == 201, response.text
    assert leaderboard.calls == [(user.id, 30, response.json()["id"])]
    assert await _outbox(session_factory) == []


@pytest.mark.asyncio
async def test_leaderboard_down_keeps_the_award_until_it_is_delivered(
    client, db_session, session_factory, monkeypatch
):
    leaderboard = FlakyLeaderboard(down=True)
    monkeypatch.setattr(leaderboard_client, "get_leaderboard_client", lambda: leaderboard)
    user = make_regular_user()

    response = await _log(client, session_factory, await _activity(db_session), user)

    # The user's submission succeeds even though the leaderboard is down...
    assert response.status_code == 201, response.text
    submission_id = uuid.UUID(response.json()["id"])
    # ...and the award waits in the outbox, scheduled for a retry.
    [pending] = await _outbox(session_factory)
    assert pending.submission_id == submission_id
    assert pending.points == 30
    assert pending.attempts == 1
    assert pending.next_attempt_at > utcnow()
    assert "Leaderboard service unavailable" in pending.last_error

    # Not due yet: a worker run leaves it alone.
    async with session_factory() as session:
        assert await award_outbox.deliver_pending(session) == 0

    # The leaderboard is back and the retry is due: the worker delivers it, exactly once.
    leaderboard.down = False
    async with session_factory() as session:
        await session.execute(update(AwardOutbox).values(next_attempt_at=utcnow() - timedelta(seconds=1)))
        await session.commit()
    async with session_factory() as session:
        assert await award_outbox.deliver_pending(session) == 1
        await session.commit()

    assert leaderboard.calls == [(user.id, 30, str(submission_id))]
    assert await _outbox(session_factory) == []


@pytest.mark.asyncio
async def test_activity_worth_no_points_still_reaches_the_shared_counters(
    client, db_session, session_factory, monkeypatch
):
    # "Every activity counts" (docs/product.md): 0 points, but someone still did it today.
    leaderboard = FlakyLeaderboard(down=False)
    monkeypatch.setattr(leaderboard_client, "get_leaderboard_client", lambda: leaderboard)
    user = make_regular_user()

    response = await _log(client, session_factory, await _activity(db_session, points=0), user)

    assert response.status_code == 201
    assert response.json()["earned_points"] == 0
    assert leaderboard.calls == [(user.id, 0, response.json()["id"])]
    assert await _outbox(session_factory) == []


@pytest.mark.asyncio
async def test_with_rabbitmq_the_award_is_published(client, db_session, session_factory, monkeypatch):
    settings = ConfigMapper.get()
    monkeypatch.setattr(settings, "RABBITMQ_URL", "amqp://guest:guest@rabbitmq:5672/")
    published: list[dict] = []

    async def fake_publish(**kwargs) -> None:
        published.append(kwargs)

    monkeypatch.setattr(message_bus, "publish_activity_logged", fake_publish)
    user = make_regular_user()

    response = await _log(client, session_factory, await _activity(db_session), user)

    assert response.status_code == 201
    [event] = published
    assert event["event_id"] == response.json()["id"]
    assert event["user_id"] == user.id and event["points"] == 30
    assert await _outbox(session_factory) == []


def test_retry_delay_doubles_up_to_the_maximum(monkeypatch):
    settings = ConfigMapper.get()
    monkeypatch.setattr(settings, "OUTBOX_POLL_SECONDS", 5.0)
    monkeypatch.setattr(settings, "OUTBOX_RETRY_MAX_SECONDS", 30.0)
    assert [award_outbox._retry_delay(n) for n in range(1, 6)] == [5, 10, 20, 30, 30]
    assert award_outbox._retry_delay(5000) == 30  # never overflows, however long it has failed


@pytest.mark.asyncio
async def test_publisher_refuses_to_report_success_without_rabbitmq(monkeypatch):
    # The outbox deletes an award only when sending didn't raise, so "not configured" must raise.
    monkeypatch.setattr(ConfigMapper.get(), "RABBITMQ_URL", None)
    with pytest.raises(RuntimeError):
        await message_bus.publish_activity_logged(
            event_id="e", user_id="u", activity_id="a", points=1, occurred_at=utcnow()
        )


# --- activities: delete with submissions, negative points --------------------------------


async def _as_admin(client: AsyncClient, session_factory):
    app = _get_app(client)
    admin = make_admin_user()

    async def override_user() -> AuthenticatedUser:
        return admin

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_session_dep] = _session_override(session_factory)
    return app


@pytest.mark.asyncio
async def test_logged_activity_cannot_be_deleted_only_deactivated(
    client, db_session, session_factory, monkeypatch
):
    monkeypatch.setattr(leaderboard_client, "get_leaderboard_client", lambda: FlakyLeaderboard(down=False))
    activity = await _activity(db_session)
    assert (await _log(client, session_factory, activity, make_regular_user())).status_code == 201

    app = await _as_admin(client, session_factory)
    try:
        response = await client.delete(f"/activities/{activity.id}")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 409
    assert "deactivate" in response.json()["error"]["message"]
    async with session_factory() as session:
        assert await session.get(Activity, activity.id) is not None
        assert len((await session.scalars(select(UserActivity))).all()) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("method, path_suffix", [("post", ""), ("put", "{id}")])
async def test_negative_points_are_rejected(client, db_session, session_factory, method, path_suffix):
    activity = await _activity(db_session)
    app = await _as_admin(client, session_factory)
    payload = {"title": "Negative", "category": "OTHER", "points": -5}
    try:
        response = await getattr(client, method)(
            "/activities/" + path_suffix.format(id=activity.id),
            json=payload if method == "post" else {"points": -5},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_publisher_channel_raises_on_unroutable_messages(monkeypatch):
    """Without on_return_raises, a mandatory message no queue receives is dropped silently
    (aio-pika only hands it to a callback), so the outbox would delete an undelivered award."""
    opened: dict = {}

    class FakeChannel:
        async def set_qos(self, **kwargs) -> None:
            return None

        async def declare_exchange(self, *args, **kwargs):
            return object()

    class FakeConnection:
        async def channel(self, **kwargs):
            opened.update(kwargs)
            return FakeChannel()

    async def fake_connect(url):
        return FakeConnection()

    monkeypatch.setattr(ConfigMapper.get(), "RABBITMQ_URL", "amqp://guest:guest@rabbitmq:5672/")
    monkeypatch.setattr(message_bus.aio_pika, "connect_robust", fake_connect)
    monkeypatch.setattr(message_bus, "_connection", None)
    monkeypatch.setattr(message_bus, "_channel", None)
    monkeypatch.setattr(message_bus, "_exchange", None)

    await message_bus._ensure_connection()

    assert opened == {"publisher_confirms": True, "on_return_raises": True}


@pytest.mark.asyncio
async def test_outbox_metrics_show_the_backlog_until_it_is_delivered(
    client, db_session, session_factory, monkeypatch
):
    leaderboard = FlakyLeaderboard(down=True)
    monkeypatch.setattr(leaderboard_client, "get_leaderboard_client", lambda: leaderboard)
    failed_before = award_outbox.DELIVERIES.labels("failed")._value.get()

    await _log(client, session_factory, await _activity(db_session), make_regular_user())

    async with session_factory() as session:
        await award_outbox.refresh_outbox_metrics(session)
    assert award_outbox.PENDING._value.get() == 1
    assert award_outbox.OLDEST_AGE._value.get() >= 0
    assert award_outbox.DELIVERIES.labels("failed")._value.get() == failed_before + 1

    leaderboard.down = False
    async with session_factory() as session:
        await session.execute(update(AwardOutbox).values(next_attempt_at=utcnow() - timedelta(seconds=1)))
        await session.commit()
    async with session_factory() as session:
        await award_outbox.deliver_pending(session)
        await session.commit()
    async with session_factory() as session:
        await award_outbox.refresh_outbox_metrics(session)
    assert award_outbox.PENDING._value.get() == 0
    assert award_outbox.OLDEST_AGE._value.get() == 0


class DownThenUpExchange:
    """A RabbitMQ exchange that refuses while `down` is True and records what it accepts."""

    def __init__(self) -> None:
        self.down = True
        self.bodies: list[dict] = []

    async def publish(self, message, **kwargs) -> None:
        if self.down:
            raise ConnectionError("broker unavailable")
        self.bodies.append(json.loads(message.body))


@pytest.fixture()
def rabbit(monkeypatch) -> DownThenUpExchange:
    fake = DownThenUpExchange()

    async def ready() -> None:
        return None

    monkeypatch.setattr(ConfigMapper.get(), "RABBITMQ_URL", "amqp://guest:guest@rabbitmq:5672/")
    monkeypatch.setattr(message_bus, "_ensure_connection", ready)
    monkeypatch.setattr(message_bus, "_exchange", fake)
    return fake


async def _deliver_due(session_factory) -> int:
    async with session_factory() as session:
        await session.execute(update(AwardOutbox).values(next_attempt_at=utcnow() - timedelta(seconds=1)))
        await session.commit()
    async with session_factory() as session:
        delivered = await award_outbox.deliver_pending(session)
        await session.commit()
    return delivered


@pytest.mark.asyncio
async def test_award_keeps_the_request_id_and_the_worker_sends_it_as_correlation_id(
    client, db_session, session_factory, rabbit
):
    activity = await _activity(db_session)
    app = _get_app(client)
    user = make_regular_user()

    async def override_user() -> AuthenticatedUser:
        return user

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_session_dep] = _session_override(session_factory)
    try:
        response = await client.post(
            "/activities/log", json={"activity_id": str(activity.id)}, headers={"X-Request-ID": "req-42.abc"}
        )
    finally:
        app.dependency_overrides.clear()

    # The broker was down during the request: the award waits, with the request's id.
    assert response.status_code == 201, response.text
    assert response.headers["X-Request-ID"] == "req-42.abc"
    [pending] = await _outbox(session_factory)
    assert pending.correlation_id == "req-42.abc"

    # The worker sends it later, outside any request: the stored id is the correlation_id.
    rabbit.down = False
    assert current_request_id() is None
    assert await _deliver_due(session_factory) == 1
    [body] = rabbit.bodies
    ActivityLoggedV1Event.model_validate(body)
    assert body["correlation_id"] == "req-42.abc"
    assert body["event_id"] == response.json()["id"]
    assert "correlation_id" not in body["data"]


@pytest.mark.asyncio
async def test_award_written_outside_a_request_publishes_a_null_correlation_id(
    db_session, session_factory, rabbit
):
    activity = await _activity(db_session)
    submission = UserActivity(
        user_id=uuid.UUID(make_regular_user().id), activity_id=activity.id, earned_points=5
    )
    db_session.add(submission)
    await db_session.flush()
    award_outbox.enqueue_award(db_session, submission)
    await db_session.commit()

    [pending] = await _outbox(session_factory)
    assert pending.correlation_id is None
    rabbit.down = False
    assert await _deliver_due(session_factory) == 1
    [body] = rabbit.bodies
    ActivityLoggedV1Event.model_validate(body)
    assert body["correlation_id"] is None


@pytest.mark.asyncio
async def test_outbox_refuses_a_correlation_id_over_128_characters(db_session, session_factory):
    activity = await _activity(db_session)
    submission = UserActivity(
        user_id=uuid.UUID(make_regular_user().id), activity_id=activity.id, earned_points=5
    )
    db_session.add(submission)
    await db_session.commit()

    async with session_factory() as session:
        session.add(
            AwardOutbox(
                submission_id=submission.id,
                user_id=submission.user_id,
                activity_id=activity.id,
                points=5,
                occurred_at=utcnow(),
                correlation_id="a" * 129,
            )
        )
        with pytest.raises(IntegrityError, match="ck_award_outbox_correlation_id_length"):
            await session.commit()
