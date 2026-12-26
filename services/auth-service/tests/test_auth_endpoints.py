import uuid
from typing import Dict

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.enums import UserRole
from app.auth.routes import GENERIC_AUTH_ERROR, GENERIC_REQUEST_ERROR
from app.models import User
from app.utils.jwt import create_reset_token, decode_token
from app.utils.security import hash_password


def _unique_email() -> str:
    return f"user_{uuid.uuid4().hex}@example.com"


@pytest.fixture
def register_user(client: TestClient):
    def _register(
        email: str, password: str = "Passphrase!1", display_name: str = "Tester"
    ):
        return client.post(
            "/auth/register",
            json={"email": email, "password": password, "display_name": display_name},
        )

    return _register


@pytest.fixture
def login_user(client: TestClient):
    def _login(email: str, password: str):
        return client.post("/auth/login", json={"email": email, "password": password})

    return _login


def test_register_endpoint_creates_user(client: TestClient):
    email = _unique_email()
    response = client.post(
        "/auth/register",
        json={"email": email, "password": "Passphrase!1", "display_name": "Tester"},
    )

    assert response.status_code == 201
    data = response.json()
    assert data["email"] == email
    assert data["roles"] == ["user"]
    assert data["display_name"] == "Tester"
    # Ensure UUID format
    uuid.UUID(data["id"])


def test_register_duplicate_email_conflict(client: TestClient, register_user):
    email = _unique_email()
    first_resp = register_user(email)
    assert first_resp.status_code == 201

    dup_resp = register_user(email)
    assert dup_resp.status_code == 409
    assert dup_resp.json()["error"]["message"] == GENERIC_REQUEST_ERROR


def test_register_password_policy_enforced(client: TestClient, register_user):
    email = _unique_email()
    resp = register_user(email, password="weakpass")
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "weak_password"


def test_login_and_refresh_flow(client: TestClient):
    email = _unique_email()
    password = "LoginReady!2"
    client.post(
        "/auth/register",
        json={"email": email, "password": password, "display_name": "Auth"},
    )

    login_resp = client.post("/auth/login", json={"email": email, "password": password})
    assert login_resp.status_code == 200
    token_payload = login_resp.json()

    assert token_payload["token_type"] == "bearer"
    access_payload = decode_token(token_payload["access_token"])
    assert access_payload["type"] == "access"
    assert access_payload["email"] == email

    refresh_resp = client.post(
        "/auth/refresh",
        json={"refresh_token": token_payload["refresh_token"]},
    )
    assert refresh_resp.status_code == 200
    refresh_data = refresh_resp.json()
    assert refresh_data["refresh_token"] != token_payload["refresh_token"]
    new_access_payload = decode_token(refresh_data["access_token"])
    assert new_access_payload["type"] == "access"
    assert new_access_payload["iat"] >= access_payload["iat"]


def test_refresh_with_revoked_token_fails(client: TestClient):
    email = _unique_email()
    password = "RotateMe!8"
    client.post(
        "/auth/register",
        json={"email": email, "password": password, "display_name": "Rotator"},
    )

    login_resp = client.post("/auth/login", json={"email": email, "password": password})
    refresh_token = login_resp.json()["refresh_token"]

    rotate_resp = client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert rotate_resp.status_code == 200

    reuse_resp = client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert reuse_resp.status_code == 401
    assert reuse_resp.json()["error"]["message"] == GENERIC_AUTH_ERROR


def test_protected_endpoint_requires_auth(client: TestClient):
    resp = client.get("/users/me")
    assert resp.status_code == 403


def test_admin_role_management_flow(client: TestClient, db_session: Session):
    admin_email = "admin@example.com"
    admin_password = "AdminPower!3"

    admin_user = User(
        email=admin_email,
        password_hash=hash_password(admin_password),
        role=UserRole.SUPER_ADMIN,
        is_active=True,
        disabled=False,
    )
    db_session.add(admin_user)
    db_session.commit()

    target_email = _unique_email()
    register_resp = client.post(
        "/auth/register",
        json={
            "email": target_email,
            "password": "UserPass!4",
            "display_name": "Target",
        },
    )
    target_id = register_resp.json()["id"]

    login_resp = client.post(
        "/auth/login", json={"email": admin_email, "password": admin_password}
    )
    assert login_resp.status_code == 200, login_resp.text
    admin_access_token = login_resp.json()["access_token"]

    list_resp = client.get(
        "/admin/users",
        headers={"Authorization": f"Bearer {admin_access_token}"},
    )
    assert list_resp.status_code == 200
    page = list_resp.json()
    assert page["total"] >= 2 and (page["limit"], page["offset"]) == (50, 0)
    assert any(user["email"] == target_email for user in page["items"])

    one = client.get(
        "/admin/users",
        params={"email": target_email, "limit": 1},
        headers={"Authorization": f"Bearer {admin_access_token}"},
    ).json()
    assert one["total"] == 1 and [u["email"] for u in one["items"]] == [target_email]

    # An offset past the bigint range is a 422, never a database error
    for huge in ("9223372036854775808", "10000001"):
        too_far = client.get(
            "/admin/users", params={"offset": huge}, headers={"Authorization": f"Bearer {admin_access_token}"}
        )
        assert too_far.status_code == 422 and too_far.json()["error"]["code"] == "validation_error"

    update_resp = client.patch(
        f"/admin/users/{target_id}/roles",
        json={"roles": ["org_admin"]},
        headers={"Authorization": f"Bearer {admin_access_token}"},
    )
    assert update_resp.status_code == 200
    assert update_resp.json()["message"] == "Role updated"

    db_session.expire_all()
    updated_user = db_session.get(User, uuid.UUID(target_id))
    assert updated_user.roles == ["org_admin"]


@pytest.mark.parametrize(
    ("role", "expected"),
    [(UserRole.USER, 403), (UserRole.ORG_ADMIN, 403), (UserRole.SUPER_ADMIN, 200)],
)
def test_only_super_admin_lists_users(
    client: TestClient, db_session: Session, role: UserRole, expected: int
) -> None:
    email, password = _unique_email(), "ListUsers!5"
    db_session.add(
        User(email=email, password_hash=hash_password(password), role=role, is_active=True, disabled=False)
    )
    db_session.commit()
    login = client.post("/auth/login", json={"email": email, "password": password})
    token = login.json()["access_token"]

    response = client.get("/admin/users", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == expected, response.text
    assert ("items" in response.json()) == (expected == 200)


def test_user_cannot_access_admin_routes(client: TestClient):
    email = _unique_email()
    password = "UserOnly!9"
    client.post(
        "/auth/register",
        json={"email": email, "password": password, "display_name": "Regular"},
    )
    login_resp = client.post("/auth/login", json={"email": email, "password": password})
    token = login_resp.json()["access_token"]

    admin_resp = client.get(
        "/admin/users", headers={"Authorization": f"Bearer {token}"}
    )
    assert admin_resp.status_code == 403


def test_disabled_user_cannot_login(client: TestClient, db_session: Session):
    email = _unique_email()
    password = "Disabled!10"
    user = User(
        email=email,
        password_hash=hash_password(password),
        role=UserRole.USER,
        is_active=False,
        disabled=True,
    )
    db_session.add(user)
    db_session.commit()

    resp = client.post("/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 401
    assert resp.json()["error"]["message"] == GENERIC_AUTH_ERROR


def test_forgot_password_triggers_email(client: TestClient, monkeypatch):
    email = _unique_email()
    client.post(
        "/auth/register",
        json={"email": email, "password": "ForgotMe!5", "display_name": "Reset"},
    )

    captured: Dict[str, str] = {}

    def fake_send_email(to_email: str, subject: str, body: str) -> None:
        captured["to"] = to_email
        captured["subject"] = subject
        captured["body"] = body

    monkeypatch.setattr("app.auth.routes.send_email", fake_send_email)

    resp = client.post("/auth/forgot-password", json={"email": email})
    assert resp.status_code == 200
    assert resp.json()["message"] == "Reset link sent if email exists"
    assert captured["to"] == email
    assert "Reset" in captured["subject"]


def test_reset_password_updates_credentials(client: TestClient, db_session: Session):
    email = _unique_email()
    old_password = "OldPass!6"
    new_password = "NewPass!7"

    register_resp = client.post(
        "/auth/register",
        json={"email": email, "password": old_password, "display_name": "Resettable"},
    )
    user_id = register_resp.json()["id"]

    user = db_session.get(User, uuid.UUID(user_id))
    reset_token = create_reset_token(subject=user_id, email=email, password_hash=user.password_hash)
    db_session.rollback()
    reset_resp = client.post(
        "/auth/reset-password",
        json={"token": reset_token, "new_password": new_password},
    )
    assert reset_resp.status_code == 200
    assert reset_resp.json()["message"] == "Password updated"

    login_resp = client.post(
        "/auth/login", json={"email": email, "password": new_password}
    )
    assert login_resp.status_code == 200


def test_update_profile_changes_display_name_and_password(client: TestClient):
    email = _unique_email()
    password = "Original!11"
    new_password = "Updated!12"

    client.post(
        "/auth/register",
        json={"email": email, "password": password, "display_name": "Original"},
    )

    login_resp = client.post("/auth/login", json={"email": email, "password": password})
    token = login_resp.json()["access_token"]

    update_resp = client.patch(
        "/users/me",
        headers={"Authorization": f"Bearer {token}"},
        json={"display_name": "Updated", "password": new_password, "current_password": password},
    )
    assert update_resp.status_code == 200
    assert update_resp.json()["message"] == "Profile updated"

    new_login = client.post(
        "/auth/login", json={"email": email, "password": new_password}
    )
    assert new_login.status_code == 200

    me_resp = client.get(
        "/users/me",
        headers={"Authorization": f"Bearer {new_login.json()['access_token']}"},
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["display_name"] == "Updated"


def test_disabled_user_cannot_refresh(client: TestClient, db_session: Session):
    email = _unique_email()
    password = "Passphrase!1"
    client.post("/auth/register", json={"email": email, "password": password})
    refresh_token = client.post("/auth/login", json={"email": email, "password": password}).json()["refresh_token"]

    user = db_session.query(User).filter(User.email == email).one()
    user.disabled = True
    db_session.commit()

    resp = client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert resp.status_code == 401
    assert resp.json()["error"]["message"] == GENERIC_AUTH_ERROR
