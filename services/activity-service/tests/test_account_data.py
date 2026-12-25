"""A person's data: export (GET /activities/my/export) and deletion (DELETE /internal/users/{id})."""

from __future__ import annotations

import datetime as dt
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session as get_session_dep
from app.core.security import AuthenticatedUser, get_current_user
from app.models.activity import Activity
from app.models.award_outbox import AwardOutbox
from app.models.base import utcnow
from app.models.user_activity import UserActivity
from tests.conftest import make_admin_user, make_regular_user
from tests.test_activity_endpoints import _get_app, _session_override

SECRET = "test-secret"  # tests/test_config.yml


async def _activity(db_session: AsyncSession, title: str = "Bike to work") -> Activity:
    activity = Activity(
        title=f"{title} {uuid.uuid4().hex[:6]}",
        category="OTHER",
        points=10,
        created_by=uuid.UUID(make_admin_user().id),
        updated_by=uuid.UUID(make_admin_user().id),
    )
    db_session.add(activity)
    await db_session.commit()
    await db_session.refresh(activity)
    return activity


async def _submission(
    db_session: AsyncSession, activity: Activity, user_id: uuid.UUID, *, pending_award: bool = False, **fields
) -> UserActivity:
    submission = UserActivity(user_id=user_id, activity_id=activity.id, earned_points=10, **fields)
    db_session.add(submission)
    await db_session.flush()
    if pending_award:
        db_session.add(
            AwardOutbox(
                submission_id=submission.id,
                user_id=user_id,
                activity_id=activity.id,
                points=10,
                occurred_at=utcnow(),
            )
        )
    await db_session.commit()
    return submission


def _as(client: AsyncClient, user: AuthenticatedUser | None, session_factory) -> None:
    app = _get_app(client)
    app.dependency_overrides[get_session_dep] = _session_override(session_factory)
    if user is None:
        app.dependency_overrides.pop(get_current_user, None)
    else:

        async def override_user() -> AuthenticatedUser:
            return user

        app.dependency_overrides[get_current_user] = override_user


async def _count(session_factory, model, user_id: uuid.UUID) -> int:
    async with session_factory() as session:
        return await session.scalar(
            select(func.count()).select_from(model).where(model.user_id == user_id)  # pylint: disable=not-callable
        )


# --- export ---


@pytest.mark.asyncio
async def test_export_has_every_log_with_all_fields_and_the_totals(client, db_session, session_factory):
    user = make_regular_user()
    me = uuid.UUID(user.id)
    bike = await _activity(db_session, "Bike to work")
    await _submission(
        db_session,
        bike,
        me,
        notes="Rainy but fine",
        attributes={"distance_km": 12},
        impact={"co2_kg": 2.52},
        proof_url="https://example.com/proof.jpg",
        idempotency_key="k-1",
        done_at=dt.datetime(2026, 12, 20, 7, 45, tzinfo=dt.UTC),
    )
    for _ in range(60):  # more than one page of /my: the export isn't paginated
        await _submission(db_session, bike, me)
    await _submission(db_session, bike, uuid.uuid4(), notes="someone else's")

    try:
        _as(client, user, session_factory)
        response = await client.get("/activities/my/export")
    finally:
        _get_app(client).dependency_overrides.clear()

    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["submissions"]) == 61
    assert body["stats"] == {"total_points": 610, "total_logs": 61, "impact": {"co2_kg": 2.52}}
    first = next(s for s in body["submissions"] if s["notes"])
    assert first["notes"] == "Rainy but fine"
    assert first["attributes"] == {"distance_km": 12}
    assert first["impact"] == {"co2_kg": 2.52}
    assert first["proof_url"] == "https://example.com/proof.jpg"
    assert first["idempotency_key"] == "k-1"
    assert first["activity_title"] == bike.title and first["activity_id"] == str(bike.id)
    assert first["created_at"]
    assert first["done_at"] == "2026-12-20T07:45:00Z"
    assert all(s["done_at"] is None for s in body["submissions"] if s is not first)
    assert {s["user_id"] for s in body["submissions"]} == {user.id}
    assert "someone else's" not in response.text


@pytest.mark.asyncio
async def test_export_of_someone_with_no_logs_is_empty_not_an_error(client, session_factory):
    try:
        _as(client, make_regular_user(), session_factory)
        body = (await client.get("/activities/my/export")).json()
    finally:
        _get_app(client).dependency_overrides.clear()
    assert body == {"submissions": [], "stats": {"total_points": 0, "total_logs": 0, "impact": {}}, "favourites": []}


@pytest.mark.asyncio
async def test_export_needs_a_login(client):
    assert (await client.get("/activities/my/export")).status_code == 401


# --- deletion ---


async def _delete(client: AsyncClient, user_id: uuid.UUID, secret: str | None = SECRET):
    headers = {"X-Internal-Secret": secret} if secret is not None else {}
    return await client.delete(f"/internal/users/{user_id}", headers=headers)


@pytest.mark.asyncio
async def test_deleting_a_person_removes_their_logs_and_unsent_awards_only(client, db_session, session_factory):
    me, other = uuid.uuid4(), uuid.uuid4()
    bike = await _activity(db_session)
    await _submission(db_session, bike, me, notes="mine")
    await _submission(db_session, bike, me, pending_award=True)
    await _submission(db_session, bike, other, pending_award=True)

    try:
        _as(client, None, session_factory)
        response = await _delete(client, me)
        assert response.status_code == 204, response.text
        assert response.content == b""
        assert await _count(session_factory, UserActivity, me) == 0
        assert await _count(session_factory, AwardOutbox, me) == 0
        # Other people and the catalogue are untouched.
        assert await _count(session_factory, UserActivity, other) == 1
        assert await _count(session_factory, AwardOutbox, other) == 1
        async with session_factory() as session:
            assert await session.get(Activity, bike.id) is not None

        # Idempotent: again, or for someone unknown, is still 204.
        assert (await _delete(client, me)).status_code == 204
        assert (await _delete(client, uuid.uuid4())).status_code == 204
    finally:
        _get_app(client).dependency_overrides.clear()


@pytest.mark.asyncio
async def test_deletion_needs_the_internal_secret(client, db_session, session_factory, monkeypatch):
    me = uuid.uuid4()
    await _submission(db_session, await _activity(db_session), me)
    try:
        _as(client, None, session_factory)
        assert (await _delete(client, me, secret=None)).status_code == 401
        refused = await _delete(client, me, secret="wrong")
        assert refused.status_code == 401
        assert refused.json()["error"]["code"] == "unauthorized"
        assert await _count(session_factory, UserActivity, me) == 1

        from app.config_utils import ConfigMapper

        monkeypatch.setattr(ConfigMapper.get(), "INTERNAL_SECRET", "")  # unset: refused, never open
        assert (await _delete(client, me, secret="")).status_code == 401
        assert await _count(session_factory, UserActivity, me) == 1
    finally:
        _get_app(client).dependency_overrides.clear()


@pytest.mark.asyncio
async def test_internal_routes_are_not_under_the_public_prefix(client, session_factory):
    try:
        _as(client, None, session_factory)
        response = await client.delete(f"/activities/internal/users/{uuid.uuid4()}", headers={"X-Internal-Secret": SECRET})
        assert response.status_code in (404, 405)
    finally:
        _get_app(client).dependency_overrides.clear()
