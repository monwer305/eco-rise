"""ADR 0010 step 2: the RabbitMQ producer publishes `activity.logged` v1, flat fields kept."""

from __future__ import annotations

import datetime as dt
import json
import uuid
from typing import Any

import aio_pika
import pytest
from eco_common.contracts.events import ActivityLoggedV1Event
from eco_common.contracts.export import DEFAULT_OUT

from app.config_utils import ConfigMapper
from app.services import message_bus

EVENT_ID = str(uuid.uuid4())
USER_ID = str(uuid.uuid4())
ACTIVITY_ID = str(uuid.uuid4())
# Not UTC on purpose: the envelope must send UTC, the flat `timestamp` stays as before.
OCCURRED_AT = dt.datetime(2026, 12, 24, 9, 30, tzinfo=dt.timezone(dt.timedelta(hours=1)))
FLAT_FIELDS = ("user_id", "activity_id", "points", "impact")


class FakeExchange:
    def __init__(self) -> None:
        self.published: list[tuple[aio_pika.Message, dict[str, Any]]] = []

    async def publish(self, message: aio_pika.Message, **kwargs: Any) -> None:
        self.published.append((message, kwargs))


@pytest.fixture()
def exchange(monkeypatch: pytest.MonkeyPatch) -> FakeExchange:
    fake = FakeExchange()

    async def ready() -> None:
        return None

    monkeypatch.setattr(ConfigMapper.get(), "RABBITMQ_URL", "amqp://guest:guest@rabbitmq:5672/")
    monkeypatch.setattr(message_bus, "_ensure_connection", ready)
    monkeypatch.setattr(message_bus, "_exchange", fake)
    return fake


async def _publish(**overrides: Any) -> None:
    kwargs: dict[str, Any] = {
        "event_id": EVENT_ID,
        "user_id": USER_ID,
        "activity_id": ACTIVITY_ID,
        "points": 10,
        "impact": {"co2_kg": 0.8},
        "occurred_at": OCCURRED_AT,
    }
    await message_bus.publish_activity_logged(**{**kwargs, **overrides})


@pytest.mark.asyncio
async def test_published_body_is_an_activity_logged_v1_envelope(exchange: FakeExchange) -> None:
    await _publish()

    [(message, kwargs)] = exchange.published
    body = json.loads(message.body)
    event = ActivityLoggedV1Event.model_validate(body)
    assert str(event.event_id) == EVENT_ID == message.message_id
    assert (body["event_type"], body["schema_version"]) == ("activity.logged", 1)
    assert body["producer"] == "activity-service"
    assert body["correlation_id"] is None
    assert body["occurred_at"] == "2026-12-24T08:30:00Z"
    assert body["data"] == {"user_id": USER_ID, "activity_id": ACTIVITY_ID, "points": 10, "impact": {"co2_kg": 0.8}, "done_at": None}
    # Same envelope keys as the committed example the consumers test against.
    example = json.loads((DEFAULT_OUT / "activity.logged.v1.example.json").read_text())
    assert set(example) <= set(body)
    assert set(body["data"]) == set(example["data"])

    assert kwargs["routing_key"] == "activity.logged"
    assert kwargs["mandatory"] is True
    assert message.delivery_mode == aio_pika.DeliveryMode.PERSISTENT
    assert message.content_type == "application/json"


@pytest.mark.asyncio
async def test_flat_fields_are_kept_for_one_release_and_equal_the_data(exchange: FakeExchange) -> None:
    await _publish()

    [(message, _)] = exchange.published
    body = json.loads(message.body)
    assert body["event"] == "activity.completed"
    assert body["event_id"] == EVENT_ID
    assert body["timestamp"] == OCCURRED_AT.isoformat()
    for field in FLAT_FIELDS:
        assert body[field] == body["data"][field], field
    assert set(body) == set(message_bus.build_activity_logged(
        event_id=EVENT_ID, user_id=USER_ID, activity_id=ACTIVITY_ID, points=1, occurred_at=OCCURRED_AT
    ))


@pytest.mark.asyncio
async def test_correlation_id_is_the_request_id_the_outbox_kept(exchange: FakeExchange) -> None:
    await _publish(correlation_id="req-42.abc")

    [(message, _)] = exchange.published
    body = json.loads(message.body)
    assert ActivityLoggedV1Event.model_validate(body).correlation_id == "req-42.abc"
    assert "correlation_id" not in body["data"]


@pytest.mark.asyncio
async def test_done_at_is_sent_in_utc_and_only_in_data(exchange: FakeExchange) -> None:
    await _publish()
    await _publish(done_at=OCCURRED_AT - dt.timedelta(hours=2))

    without, body = (json.loads(message.body) for message, _ in exchange.published)
    assert body["data"].pop("done_at") == "2026-12-24T06:30:00Z"
    assert without["data"].pop("done_at") is None
    assert body == without  # occurred_at and every flat field are as before


@pytest.mark.asyncio
async def test_zero_points_without_impact_is_still_published(exchange: FakeExchange) -> None:
    await _publish(points=0, impact=None)

    [(message, _)] = exchange.published
    body = json.loads(message.body)
    assert body["data"]["points"] == 0 and body["data"]["impact"] == {}
    assert body["points"] == 0 and body["impact"] == {}


@pytest.mark.parametrize(
    ("overrides", "path"),
    [
        ({"user_id": "not-a-uuid-secret"}, "data.user_id"),
        ({"impact": {"co2_kg": -1.5}}, "data.impact.co2_kg"),
        ({"occurred_at": dt.datetime(2026, 12, 24, 9, 30)}, "occurred_at"),
        ({"done_at": dt.datetime(2026, 12, 24, 9, 30)}, "data.done_at"),
    ],
)
@pytest.mark.asyncio
async def test_award_outside_the_contract_raises_without_quoting_it(
    exchange: FakeExchange, overrides: dict[str, Any], path: str
) -> None:
    # The outbox keeps the award and retries; its last_error and log must not echo the values.
    with pytest.raises(ValueError) as caught:
        await _publish(**overrides)

    assert path in str(caught.value)
    assert "not-a-uuid-secret" not in str(caught.value) and "-1.5" not in str(caught.value)
    assert exchange.published == []
