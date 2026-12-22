import uuid

from fastapi.testclient import TestClient

from app.core.security import (
    GENERIC_AUTH_ERROR,
    GENERIC_AUTH_REQUIRED,
    get_token_payload,
    require_super_admin,
)
from app.config_utils import ConfigMapper

INTERNAL_SECRET = "test-secret"


def _post_score(
    client: TestClient,
    user_id: uuid.UUID,
    points: int,
    *,
    event_id: uuid.UUID | None = None,
    occurred_at: str | None = None,
    expected_status: int = 201,
) -> dict:
    settings = ConfigMapper.get()
    assert settings.INTERNAL_SECRET == INTERNAL_SECRET
    body = {"event_id": str(event_id or uuid.uuid4()), "user_id": str(user_id), "points": points}
    if occurred_at:
        body["occurred_at"] = occurred_at
    response = client.post(
        "/internal/leaderboard/update",
        headers={"X-Internal-Secret": INTERNAL_SECRET},
        json=body,
    )
    assert response.status_code == expected_status, response.text
    return response.json()


def test_global_leaderboard_initially_empty(client: TestClient) -> None:
    response = client.get("/leaderboard/global")
    assert response.status_code == 200
    payload = response.json()
    assert payload == {"items": [], "total": 0, "limit": 50, "offset": 0}


def test_internal_update_reflected_in_leaderboards(client: TestClient, everyone_public) -> None:
    user_id = uuid.uuid4()
    _post_score(client, user_id, 75)

    global_resp = client.get("/leaderboard/global")
    monthly_resp = client.get("/leaderboard/monthly")

    for resp in (global_resp, monthly_resp):
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 1
        assert len(data["items"]) == 1
        entry = data["items"][0]
        assert entry["user_id"] == str(user_id)
        assert entry["total_points"] == 75
        assert entry["monthly_points"] == 75
        assert entry["rank"] == 1


def test_leaderboard_me_returns_rank(client: TestClient) -> None:
    leader_id = uuid.uuid4()
    challenger_id = uuid.uuid4()

    _post_score(client, leader_id, 150)
    _post_score(client, challenger_id, 90)

    def override_payload() -> dict:
        return {"sub": str(challenger_id), "roles": ["user"]}

    client.app.dependency_overrides[get_token_payload] = override_payload
    response = client.get("/leaderboard/me")
    client.app.dependency_overrides.pop(get_token_payload, None)

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["user_id"] == str(challenger_id)
    assert data["rank_global"] == 2
    assert data["rank_monthly"] == 2
    assert data["total_points"] == 90
    assert data["monthly_points"] == 90


def test_leaderboard_me_handles_unknown_user(client: TestClient) -> None:
    def override_payload() -> dict:
        return {"sub": str(uuid.uuid4()), "roles": ["user"]}

    client.app.dependency_overrides[get_token_payload] = override_payload
    response = client.get("/leaderboard/me")
    client.app.dependency_overrides.pop(get_token_payload, None)

    assert response.status_code == 200
    data = response.json()
    assert data["rank_global"] is None
    assert data["total_points"] == 0


def test_leaderboard_me_requires_auth(client: TestClient) -> None:
    response = client.get("/leaderboard/me")
    assert response.status_code == 401
    assert response.json()["error"]["message"] == GENERIC_AUTH_REQUIRED


def test_admin_recalculate_requires_super_admin(client: TestClient) -> None:
    response = client.post("/admin/leaderboard/recalculate")
    assert response.status_code == 401

    client.app.dependency_overrides[require_super_admin] = lambda: {"sub": str(uuid.uuid4()), "roles": ["super_admin"]}
    response = client.post("/admin/leaderboard/recalculate")
    client.app.dependency_overrides.pop(require_super_admin, None)

    assert response.status_code == 200
    assert response.json()["status"] == "rebuild started"
