import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_current_user, AuthenticatedUser, GENERIC_AUTH_REQUIRED
from app.api.routes import submissions  # noqa: F401
from app.services import leaderboard_client as leaderboard_client_module
from app.models.activity import Activity
from app.models.user_activity import UserActivity
from app.api.deps import get_session as get_session_dep
from eco_common.enums import UserRole

from tests.conftest import make_admin_user, make_regular_user


def _get_app(client: AsyncClient):
    transport = client._transport  # type: ignore[attr-defined]
    return getattr(transport, "app", None)


def _session_override(session_factory):
    async def override():
        session = session_factory()
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()

    return override


@pytest.mark.asyncio
async def test_admin_can_create_activity(client: AsyncClient, db_session: AsyncSession, session_factory):
    app = _get_app(client)

    admin_user = make_admin_user()

    async def override_user() -> AuthenticatedUser:
        return admin_user

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_session_dep] = _session_override(session_factory)

    payload = {
        "title": "Beach Cleanup",
        "description": "Organise a community cleanup",
        "category": "CLEANUP",
        "points": 100,
        "image_url": "https://example.com/cleanup.jpg",
    }

    response = await client.post("/activities/", json=payload)
    app.dependency_overrides.clear()

    assert response.status_code == 201, response.text
    data = response.json()
    assert data["title"] == payload["title"]
    assert data["points"] == payload["points"]

    result = await db_session.execute(select(Activity))
    activities = result.scalars().all()
    assert len(activities) == 1
    record = activities[0]
    assert record.title == payload["title"]
    assert record.created_by == uuid.UUID(admin_user.id)


@pytest.mark.asyncio
async def test_admin_cannot_create_duplicate_titles(client: AsyncClient, db_session: AsyncSession, session_factory):
    app = _get_app(client)
    admin_user = make_admin_user()

    async def override_user() -> AuthenticatedUser:
        return admin_user

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_session_dep] = _session_override(session_factory)

    payload = {
        "title": "Community Cleanup",
        "description": "Morning cleanup",
        "category": "CLEANUP",
        "points": 20,
    }

    first = await client.post("/activities/", json=payload)
    assert first.status_code == 201

    duplicate = await client.post("/activities/", json={**payload, "points": 30})
    app.dependency_overrides.clear()
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["message"] == "Activity title already exists"


@pytest.mark.asyncio
async def test_user_log_activity_and_stats(client: AsyncClient, db_session: AsyncSession, session_factory, monkeypatch):
    activity = Activity(
        title="Tree Planting",
        description="Plant trees",
        category="OTHER",
        points=50,
        image_url="https://example.com/tree.jpg",
        created_by=uuid.uuid4(),
        updated_by=uuid.uuid4(),
        metadata_schema={
            "type": "object",
            "properties": {
                "attendees": {"type": "integer", "minimum": 1},
            },
            "required": ["attendees"],
        },
        scoring_rule={
            "type": "jsonata",
            "expression": "default_points + (attendees * 5)",
            "default": 50,
        },
    )
    db_session.add(activity)
    await db_session.commit()
    await db_session.refresh(activity)

    class StubLeaderboard:
        def __init__(self) -> None:
            self.calls = []

        async def award_points(
            self, *, event_id: str, user_id: str, points: int, occurred_at: str, **_extra
        ) -> None:
            self.calls.append((user_id, points, event_id))

    stub = StubLeaderboard()
    monkeypatch.setattr(leaderboard_client_module, "get_leaderboard_client", lambda: stub)

    app = _get_app(client)
    user = make_regular_user()

    async def override_user() -> AuthenticatedUser:
        return user

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_session_dep] = _session_override(session_factory)

    log_payload = {
        "activity_id": str(activity.id),
        "proof_url": "https://example.com/proof.jpg",
        "notes": "Saturday morning",
        "attributes": {"attendees": 3},
    }

    response = await client.post("/activities/log", json=log_payload)
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["activity_id"] == str(activity.id)
    assert data["earned_points"] == 65

    assert stub.calls == [(user.id, 65, data["id"])]  # event id is the submission id

    submissions_resp = await client.get("/activities/my")
    stats_resp = await client.get("/activities/my/stats")
    app.dependency_overrides.clear()

    assert submissions_resp.status_code == 200
    assert len(submissions_resp.json()["items"]) == 1
    assert submissions_resp.json()["total"] == 1
    assert stats_resp.json()["total_points"] == 65

    result = await db_session.execute(select(UserActivity))
    records = result.scalars().all()
    assert len(records) == 1


@pytest.mark.asyncio
async def test_user_can_log_activity_multiple_times(client: AsyncClient, db_session: AsyncSession, session_factory, monkeypatch):
    activity = Activity(
        title="Recycling Drive",
        category="RECYCLING",
        points=25,
        created_by=uuid.uuid4(),
        updated_by=uuid.uuid4(),
    )
    db_session.add(activity)
    await db_session.commit()
    await db_session.refresh(activity)

    class Stub:
        def __init__(self) -> None:
            self.calls = []

        async def award_points(self, **kwargs) -> None:
            self.calls.append((kwargs["user_id"], kwargs["points"], kwargs["event_id"]))

    stub = Stub()
    monkeypatch.setattr(leaderboard_client_module, "get_leaderboard_client", lambda: stub)

    app = _get_app(client)
    user = make_regular_user()

    async def override_user() -> AuthenticatedUser:
        return user

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_session_dep] = _session_override(session_factory)

    payload = {"activity_id": str(activity.id)}
    first = await client.post("/activities/log", json=payload)
    assert first.status_code == 201
    second = await client.post("/activities/log", json=payload)
    app.dependency_overrides.clear()
    assert second.status_code == 201

    result = await db_session.execute(select(UserActivity))
    records = result.scalars().all()
    assert len(records) == 2
    assert len(stub.calls) == 2


@pytest.mark.asyncio
async def test_log_activity_validates_metadata_schema(client: AsyncClient, db_session: AsyncSession, session_factory):
    owner = uuid.uuid4()
    activity = Activity(
        title="Tree Planting",
        category="OTHER",
        points=10,
        metadata_schema={
            "type": "object",
            "properties": {
                "trees_planted": {"type": "integer", "minimum": 1}
            },
            "required": ["trees_planted"],
        },
        created_by=owner,
        updated_by=owner,
    )
    db_session.add(activity)
    await db_session.commit()
    await db_session.refresh(activity)

    app = _get_app(client)
    user = make_regular_user()

    async def override_user() -> AuthenticatedUser:
        return user

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_session_dep] = _session_override(session_factory)

    payload = {"activity_id": str(activity.id)}
    response = await client.post("/activities/log", json=payload)
    app.dependency_overrides.clear()
    assert response.status_code == 422
    assert "trees_planted" in response.json()["error"]["message"]


@pytest.mark.asyncio
async def test_log_activity_dynamic_scoring(client: AsyncClient, db_session: AsyncSession, session_factory, monkeypatch):
    owner = uuid.uuid4()
    activity = Activity(
        title="Bike Ride",
        category="OTHER",
        points=10,
        metadata_schema={
            "type": "object",
            "properties": {
                "distance_km": {"type": "number", "minimum": 0}
            },
            "required": ["distance_km"],
        },
        scoring_rule={
            "type": "linear",
            "field": "distance_km",
            "multiplier": 5,
        },
        created_by=owner,
        updated_by=owner,
    )
    db_session.add(activity)
    await db_session.commit()
    await db_session.refresh(activity)

    class Stub:
        def __init__(self) -> None:
            self.calls = []

        async def award_points(self, **kwargs) -> None:
            self.calls.append((kwargs["user_id"], kwargs["points"], kwargs["event_id"]))

    stub = Stub()
    monkeypatch.setattr(leaderboard_client_module, "get_leaderboard_client", lambda: stub)

    app = _get_app(client)
    user = make_regular_user()

    async def override_user() -> AuthenticatedUser:
        return user

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_session_dep] = _session_override(session_factory)

    payload = {
        "activity_id": str(activity.id),
        "attributes": {"distance_km": 4.2},
    }
    response = await client.post("/activities/log", json=payload)
    app.dependency_overrides.clear()
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["earned_points"] == 21
    assert data["attributes"] == {"distance_km": 4.2}
    assert stub.calls and stub.calls[0][1] == 21
    assert stub.calls[0][2] == data["id"]  # event id is the submission id


@pytest.mark.asyncio
async def test_admin_can_filter_submissions(client: AsyncClient, db_session: AsyncSession, session_factory):
    user_uuid = uuid.uuid4()
    activity_uuid = uuid.uuid4()

    activity = Activity(
        id=activity_uuid,
        title="Campus Cleanup",
        category="CLEANUP",
        points=10,
        created_by=user_uuid,
        updated_by=user_uuid,
    )
    db_session.add(activity)
    db_session.add(
        UserActivity(
            user_id=user_uuid,
            activity_id=activity_uuid,
            earned_points=10,
        )
    )
    await db_session.commit()

    app = _get_app(client)
    admin_user = make_admin_user()

    async def override_user() -> AuthenticatedUser:
        return admin_user

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_session_dep] = _session_override(session_factory)

    response = await client.get(
        f"/activities/submissions?user_id={user_uuid}&activity_id={activity_uuid}"
    )
    app.dependency_overrides.clear()

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["total"], body["limit"], body["offset"]) == (1, 50, 0)
    assert len(body["items"]) == 1
    assert body["items"][0]["activity_id"] == str(activity_uuid)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("role", "submissions_status", "create_status"),
    [(UserRole.USER, 403, 403), (UserRole.ORG_ADMIN, 403, 201), (UserRole.SUPER_ADMIN, 200, 201)],
)
async def test_only_super_admin_reads_submissions(
    client: AsyncClient, session_factory, role: UserRole, submissions_status: int, create_status: int
) -> None:
    app = _get_app(client)
    caller = AuthenticatedUser(id=str(uuid.uuid4()), email="caller@example.com", roles=[role])
    app.dependency_overrides[get_current_user] = lambda: caller
    app.dependency_overrides[get_session_dep] = _session_override(session_factory)

    listed = await client.get("/activities/submissions")
    # org_admin keeps the catalogue: it shows nobody's data
    created = await client.post(
        "/activities/", json={"title": "Role check", "category": "CLEANUP", "points": 1}
    )
    app.dependency_overrides.clear()

    assert listed.status_code == submissions_status, listed.text
    assert created.status_code == create_status, created.text


@pytest.mark.asyncio
async def test_requires_auth_for_protected_routes(client: AsyncClient):
    response = await client.post("/activities/log", json={"activity_id": str(uuid.uuid4())})
    assert response.status_code == 401
    assert response.json()["error"]["message"] == GENERIC_AUTH_REQUIRED


@pytest.mark.asyncio
async def test_public_activity_list_only_returns_active(client: AsyncClient, db_session: AsyncSession):
    owner = uuid.uuid4()
    active = Activity(
        title="Community Garden",
        category="OTHER",
        points=30,
        is_active=True,
        created_by=owner,
        updated_by=owner,
    )
    inactive = Activity(
        title="Archived Campaign",
        category="OTHER",
        points=20,
        is_active=False,
        created_by=owner,
        updated_by=owner,
    )
    db_session.add_all([active, inactive])
    await db_session.commit()

    response = await client.get("/activities/")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert len(data["items"]) == 1
    assert data["items"][0]["title"] == "Community Garden"


@pytest.mark.asyncio
async def test_get_activity_returns_404_when_inactive(client: AsyncClient, db_session: AsyncSession):
    owner = uuid.uuid4()
    activity = Activity(
        title="Dorm Recycling",
        category="RECYCLING",
        points=15,
        is_active=False,
        created_by=owner,
        updated_by=owner,
    )
    db_session.add(activity)
    await db_session.commit()

    resp_active = await client.get("/activities/")
    assert resp_active.status_code == 200

    response = await client.get(f"/activities/{activity.id}")
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_admin_can_update_activity(client: AsyncClient, db_session: AsyncSession, session_factory):
    owner = uuid.uuid4()
    activity = Activity(
        title="Bike to Work",
        category="OTHER",
        points=25,
        created_by=owner,
        updated_by=owner,
    )
    db_session.add(activity)
    await db_session.commit()
    await db_session.refresh(activity)

    app = _get_app(client)
    admin_user = make_admin_user()

    async def override_user() -> AuthenticatedUser:
        return admin_user

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_session_dep] = _session_override(session_factory)

    payload = {"title": "Bike to Campus", "points": 40}
    response = await client.put(f"/activities/{activity.id}", json=payload)
    app.dependency_overrides.clear()

    assert response.status_code == 200
    data = response.json()
    assert data["title"] == "Bike to Campus"
    assert data["points"] == 40

    result = await db_session.get(Activity, activity.id)
    await db_session.refresh(result)
    assert result.updated_by == uuid.UUID(admin_user.id)


@pytest.mark.asyncio
async def test_admin_toggle_activity(client: AsyncClient, db_session: AsyncSession, session_factory):
    owner = uuid.uuid4()
    activity = Activity(
        title="Paperless Office",
        category="EDUCATION",
        points=10,
        created_by=owner,
        updated_by=owner,
    )
    db_session.add(activity)
    await db_session.commit()
    await db_session.refresh(activity)

    app = _get_app(client)
    admin_user = make_admin_user()

    async def override_user() -> AuthenticatedUser:
        return admin_user

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_session_dep] = _session_override(session_factory)

    response = await client.patch(f"/activities/{activity.id}/activate?is_active=false")
    app.dependency_overrides.clear()

    assert response.status_code == 200
    data = response.json()
    assert data["is_active"] is False

    await db_session.refresh(activity)
    assert activity.is_active is False


@pytest.mark.asyncio
async def test_admin_can_delete_activity(client: AsyncClient, db_session: AsyncSession, session_factory):
    owner = uuid.uuid4()
    activity = Activity(
        title="Solar Workshop",
        category="EDUCATION",
        points=60,
        created_by=owner,
        updated_by=owner,
    )
    db_session.add(activity)
    await db_session.commit()
    await db_session.refresh(activity)

    app = _get_app(client)
    admin_user = make_admin_user()

    async def override_user() -> AuthenticatedUser:
        return admin_user

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_session_dep] = _session_override(session_factory)

    response = await client.delete(f"/activities/{activity.id}")
    app.dependency_overrides.clear()

    assert response.status_code == 204
    async with session_factory() as verify_session:
        assert await verify_session.get(Activity, activity.id) is None


@pytest.mark.asyncio
async def test_log_activity_rejects_bad_proof_url(client: AsyncClient, db_session: AsyncSession, session_factory):
    owner = uuid.uuid4()
    activity = Activity(
        title="Battery Recycling",
        category="RECYCLING",
        points=5,
        created_by=owner,
        updated_by=owner,
    )
    db_session.add(activity)
    await db_session.commit()
    await db_session.refresh(activity)

    app = _get_app(client)
    user = make_regular_user()

    async def override_user() -> AuthenticatedUser:
        return user

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_session_dep] = _session_override(session_factory)

    payload = {
        "activity_id": str(activity.id),
        "proof_url": "ftp://example.com/proof",
    }
    response = await client.post("/activities/log", json=payload)
    app.dependency_overrides.clear()

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert error["fields"][0]["field"] == "body.proof_url"
    assert error["fields"][0]["message"] == "URL scheme should be 'http' or 'https'"


@pytest.mark.asyncio
async def test_log_activity_invalid_user_id(client: AsyncClient, db_session: AsyncSession, session_factory):
    owner = uuid.uuid4()
    activity = Activity(
        title="LED Upgrade",
        category="ENERGY",
        points=35,
        created_by=owner,
        updated_by=owner,
    )
    db_session.add(activity)
    await db_session.commit()
    await db_session.refresh(activity)

    app = _get_app(client)
    user = make_regular_user()
    user.id = "not-a-uuid"

    async def override_user() -> AuthenticatedUser:
        return user
    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_session_dep] = _session_override(session_factory)

    payload = {"activity_id": str(activity.id)}
    response = await client.post("/activities/log", json=payload)
    app.dependency_overrides.clear()

    assert response.status_code == 400
    assert response.json()["error"]["message"] == "Invalid user id"


@pytest.mark.asyncio
async def test_log_activity_returns_404_for_missing_activity(client: AsyncClient, session_factory):
    app = _get_app(client)
    user = make_regular_user()

    async def override_user() -> AuthenticatedUser:
        return user
    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_session_dep] = _session_override(session_factory)

    payload = {"activity_id": str(uuid.uuid4())}
    response = await client.post("/activities/log", json=payload)
    app.dependency_overrides.clear()

    assert response.status_code == 404
    assert response.json()["error"]["message"] == "Activity not found"


@pytest.mark.asyncio
@pytest.mark.parametrize("redis_url", [None, "redis://127.0.0.1:1"])  # unset, nothing listening
async def test_configured_rate_limit_applies_to_submissions(
    client: AsyncClient, db_session: AsyncSession, session_factory, monkeypatch, redis_url
):
    """Regression: submissions used the import-time default limiter (1/min) instead of
    the one configured from settings, so every user was limited to one log per minute.
    And a Redis that's away never fails a log (known issue #63): the limit holds without it."""

    from app.utils import rate_limit

    rate_limit.configure_submission_rate_limiter(2, 60, redis_url)  # restored by the autouse fixture

    activity = Activity(
        title=f"Rate limited {uuid.uuid4()}",
        category="OTHER",
        points=5,
        created_by=uuid.uuid4(),
        updated_by=uuid.uuid4(),
    )
    db_session.add(activity)
    await db_session.commit()

    class NoopLeaderboard:
        async def award_points(self, **kwargs) -> None:
            return None

    monkeypatch.setattr(leaderboard_client_module, "get_leaderboard_client", lambda: NoopLeaderboard())
    app = _get_app(client)
    user = make_regular_user()

    async def override_user() -> AuthenticatedUser:
        return user

    app.dependency_overrides[get_current_user] = override_user
    app.dependency_overrides[get_session_dep] = _session_override(session_factory)

    async def log() -> tuple[int, int]:
        answer = await client.post("/activities/log", json={"activity_id": str(activity.id)})
        answers.append(answer)
        saved = select(func.count()).select_from(UserActivity).where(UserActivity.activity_id == activity.id)
        return answer.status_code, await db_session.scalar(saved)

    answers: list = []
    results = [await log() for _ in range(3)]
    app.dependency_overrides.clear()
    assert results == [(201, 1), (201, 2), (429, 2)]
    assert 1 <= int(answers[-1].headers["Retry-After"]) <= 60


@pytest.mark.asyncio
async def test_catalogue_pages_are_stable_and_complete(client: AsyncClient, db_session: AsyncSession):
    admin_id = uuid.UUID(make_admin_user().id)
    for n in range(5):
        db_session.add(Activity(title=f"Paged {n}", category="OTHER", points=1, created_by=admin_id, updated_by=admin_id))
    await db_session.commit()

    seen = []
    for offset in (0, 2, 4):
        body = (await client.get(f"/activities/?limit=2&offset={offset}")).json()
        assert body["total"] == 5 and body["limit"] == 2 and body["offset"] == offset
        seen += [item["title"] for item in body["items"]]
    assert seen == [f"Paged {n}" for n in range(5)]  # every item once, in order

    assert (await client.get("/activities/?limit=500")).status_code == 422
    # Past Postgres' bigint, the offset used to reach SQL (a 500); now it's a 422
    huge = await client.get("/activities/?offset=9223372036854775808")
    assert huge.status_code == 422 and huge.json()["error"]["code"] == "validation_error"
