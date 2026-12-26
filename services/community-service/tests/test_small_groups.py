"""Amounts need at least three people behind them (ADR 0016)."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config_utils import ConfigMapper, Settings
from tests.test_community import _event
from tests.test_leaderboard_endpoints import INTERNAL_SECRET

A, B, C = (uuid.UUID(int=n) for n in range(1, 4))
PEOPLE = [uuid.uuid4() for _ in range(9)]


def _log(client: TestClient, activity: uuid.UUID, people: list[uuid.UUID], **impact: float) -> None:
    for person in people:
        _event(client, person, activity, impact=impact)


@pytest.mark.parametrize("people", [0, 1, 2, 3])
def test_totals_need_three_people_and_the_count_never_does(client: TestClient, people: int) -> None:
    _log(client, A, PEOPLE[:people] * 2, co2_kg=1.5)
    total = client.get("/community/impact").json()
    assert (total["people"], total["amounts_shown"]) == (people, people == 3)
    assert (total["logs"], total["impact"]) == ((6, {"co2_kg": 9.0}) if people == 3 else (people, {}))


def test_a_metric_of_one_person_is_left_out_of_the_total(client: TestClient) -> None:
    _log(client, A, PEOPLE[:5], co2_kg=1)
    _log(client, A, PEOPLE[:5])
    _event(client, PEOPLE[0], B, impact={"trees": 4})
    _log(client, C, PEOPLE[1:4])
    total = client.get("/community/impact").json()
    assert total["amounts_shown"] and total["logs"] == 14 and total["impact"] == {"co2_kg": 5.0}


def test_a_deleted_person_still_counts(client: TestClient) -> None:
    _log(client, A, PEOPLE[:3], co2_kg=2)
    before = client.get("/community/impact").json()
    gone = client.delete(f"/internal/users/{PEOPLE[0]}", headers={"X-Internal-Secret": INTERNAL_SECRET})
    assert gone.status_code < 300
    assert client.get("/community/impact").json() == before and before["amounts_shown"]


def test_the_setting_cannot_switch_it_off() -> None:
    with pytest.raises(ValidationError):
        Settings(**{**ConfigMapper.get().model_dump(), "COMMUNITY_MIN_PEOPLE": 2})
