"""The deletion tombstone (ADR 0007, known issues #11 and #35): nothing is written for a deleted id."""

from __future__ import annotations

import asyncio
import uuid

import httpx
import pytest
import respx
from sqlalchemy import func, select

from app.api.deps import get_session as get_session_dep
from app.models.award_outbox import AwardOutbox
from app.models.deleted_user import DeletedUser
from app.models.favourite_activity import FavouriteActivity
from app.models.user_activity import UserActivity
from app.services import limits
from tests.test_account_data import _activity, _count, _delete, _get_app
from tests.test_activity_endpoints import _session_override

VERIFY_URL = "http://auth-service/auth/verify"
AUTH = {"Authorization": "Bearer valid-looking-token"}


@pytest.fixture()
def real_auth(client, session_factory):
    """Requests go through get_current_user; auth-service's /auth/verify is mocked as valid."""
    me = uuid.uuid4()
    _get_app(client).dependency_overrides[get_session_dep] = _session_override(session_factory)
    with respx.mock(assert_all_called=False) as router:
        router.get(VERIFY_URL).mock(
            return_value=httpx.Response(200, json={"id": str(me), "email": "gone@example.com", "roles": ["user"]})
        )
        router.post("http://leaderboard-service/internal/leaderboard/update").mock(return_value=httpx.Response(201))
        yield me
    _get_app(client).dependency_overrides.clear()


async def _written(session_factory, me: uuid.UUID) -> dict[str, int]:
    return {m.__tablename__: await _count(session_factory, m, me) for m in (UserActivity, AwardOutbox, FavouriteActivity)}


def _refused(response) -> None:
    assert response.status_code == 401, response.text
    assert response.json() == {"error": {"code": "unauthorized", "message": "Authentication failed"}}
    assert "delet" not in response.text.lower()


@pytest.mark.asyncio
async def test_a_deleted_person_can_neither_log_nor_save_favourites(client, db_session, session_factory, real_auth):
    bike = await _activity(db_session)
    ok = await client.post("/activities/log", json={"activity_id": str(bike.id)}, headers=AUTH)
    assert ok.status_code == 201, ok.text  # the same token works before the deletion
    assert (await _delete(client, real_auth)).status_code == 204

    _refused(await client.post("/activities/log", json={"activity_id": str(bike.id)}, headers=AUTH))
    keyed = {**AUTH, "Idempotency-Key": "k-1"}
    _refused(await client.post("/activities/log", json={"activity_id": str(bike.id)}, headers=keyed))
    _refused(await client.put("/activities/my/favourites", json={"activity_ids": [str(bike.id)]}, headers=AUTH))
    _refused(await client.put("/activities/my/favourites", json={"activity_ids": []}, headers=AUTH))
    assert await _written(session_factory, real_auth) == {"user_activities": 0, "award_outbox": 0, "favourite_activities": 0}


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["log", "favourites"])
async def test_a_write_whose_token_check_passed_before_the_deletion_is_refused(
    route, client, db_session, session_factory, real_auth, monkeypatch
):
    """#11 / #35: auth-service said the token is fine, then the account's deletion ran here, and
    only then did the request reach the per-person lock. Without the tombstone it was saved."""
    bike = await _activity(db_session)
    real_lock = limits.lock_user_logs

    async def delete_first(session, user_id):
        assert (await _delete(client, user_id)).status_code == 204  # commits in its own session
        await real_lock(session, user_id)

    # Only the requests' path: the internal delete imported its own reference to the real lock.
    monkeypatch.setattr(limits, "lock_user_logs", delete_first)
    if route == "log":
        response = await client.post("/activities/log", json={"activity_id": str(bike.id)}, headers=AUTH)
    else:
        response = await client.put("/activities/my/favourites", json={"activity_ids": [str(bike.id)]}, headers=AUTH)
    _refused(response)
    assert await _written(session_factory, real_auth) == {"user_activities": 0, "award_outbox": 0, "favourite_activities": 0}


@pytest.mark.asyncio
async def test_deletion_writes_one_tombstone_and_stays_idempotent(client, session_factory, real_auth):
    for _ in range(3):
        assert (await _delete(client, real_auth)).status_code == 204
    async with session_factory() as session:
        rows = (await session.scalars(select(DeletedUser))).all()
        assert [r.user_id for r in rows] == [real_auth]
        assert rows[0].deleted_at.tzinfo is not None
        assert await session.scalar(select(func.count()).select_from(DeletedUser)) == 1


@pytest.mark.asyncio
async def test_concurrent_deletions_of_one_account_all_succeed(client, session_factory, real_auth):
    responses = await asyncio.gather(*(_delete(client, real_auth) for _ in range(4)))
    assert [r.status_code for r in responses] == [204] * 4
    async with session_factory() as session:
        assert await session.scalar(select(func.count()).select_from(DeletedUser)) == 1


@pytest.mark.asyncio
async def test_other_people_still_log_after_someone_is_deleted(client, db_session, session_factory, real_auth):
    bike = await _activity(db_session)
    assert (await _delete(client, uuid.uuid4())).status_code == 204
    response = await client.post("/activities/log", json={"activity_id": str(bike.id)}, headers=AUTH)
    assert response.status_code == 201, response.text
    assert (await _written(session_factory, real_auth))["user_activities"] == 1
