"""The last active super admin can't be deleted or demoted (known issue #10)."""

from __future__ import annotations

import threading
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from app.enums import UserRole
from app.models import AccountDeletion, User
from app.utils.security import hash_password

PASSWORD = "AdminPower!3"
LAST = {
    "error": {
        "code": "last_super_admin",
        "message": "This is the only super admin. Make someone else a super admin first.",
    }
}


@pytest.fixture(scope="module")
def password_hash() -> str:
    return hash_password(PASSWORD)  # bcrypt once for the module, not per user


@pytest.fixture()
def make_user(db_session, password_hash):
    def _make(role: UserRole = UserRole.SUPER_ADMIN, **fields) -> uuid.UUID:
        user = User(
            email=f"sa_{uuid.uuid4().hex}@example.com",
            password_hash=password_hash,
            role=role,
            is_active=fields.pop("is_active", True),
            disabled=fields.pop("disabled", False),
        )
        db_session.add(user)
        db_session.commit()
        return user.id

    return _make


def _auth(client: TestClient, db_session, user_id: uuid.UUID) -> dict[str, str]:
    email = db_session.get(User, user_id).email
    db_session.rollback()
    login = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _set_role(client: TestClient, auth: dict, user_id: uuid.UUID, role: UserRole):
    return client.patch(f"/admin/users/{user_id}/roles", headers=auth, json={"roles": [role.value]})


def _delete_me(client: TestClient, auth: dict):
    return client.request("DELETE", "/users/me", headers=auth, json={"password": PASSWORD})


def _super_admins(db_session) -> list[uuid.UUID]:
    db_session.expire_all()
    ids = [u.id for u in db_session.query(User).filter(User.role == UserRole.SUPER_ADMIN).all()]
    db_session.rollback()
    return ids


def test_the_only_super_admin_cannot_delete_their_account(client: TestClient, db_session, make_user):
    admin = make_user()
    response = _delete_me(client, _auth(client, db_session, admin))
    assert response.status_code == 409 and response.json() == LAST
    assert _super_admins(db_session) == [admin]
    assert db_session.query(AccountDeletion).count() == 0


@pytest.mark.parametrize("role", [UserRole.USER, UserRole.ORG_ADMIN])
def test_the_only_super_admin_cannot_demote_themselves(client: TestClient, db_session, make_user, role):
    admin = make_user()
    response = _set_role(client, _auth(client, db_session, admin), admin, role)
    assert response.status_code == 409 and response.json() == LAST
    assert _super_admins(db_session) == [admin]


def test_the_only_super_admin_can_still_be_given_the_same_role(client: TestClient, db_session, make_user):
    admin = make_user()
    assert _set_role(client, _auth(client, db_session, admin), admin, UserRole.SUPER_ADMIN).status_code == 200
    assert _super_admins(db_session) == [admin]


def test_with_two_super_admins_one_can_be_demoted_then_not_the_other(client: TestClient, db_session, make_user):
    first, second = make_user(), make_user()
    auth = _auth(client, db_session, first)
    assert _set_role(client, auth, second, UserRole.USER).status_code == 200
    assert _super_admins(db_session) == [first]

    response = _set_role(client, auth, first, UserRole.ORG_ADMIN)
    assert response.status_code == 409 and response.json() == LAST


def test_with_two_super_admins_one_can_demote_themselves(client: TestClient, db_session, make_user):
    first, second = make_user(), make_user()
    assert _set_role(client, _auth(client, db_session, first), first, UserRole.USER).status_code == 200
    assert _super_admins(db_session) == [second]


def test_with_two_super_admins_one_can_delete_their_account_then_not_the_other(
    client: TestClient, db_session, make_user
):
    first, second = make_user(), make_user()
    assert _delete_me(client, _auth(client, db_session, first)).status_code == 202
    assert _super_admins(db_session) == [second]

    response = _delete_me(client, _auth(client, db_session, second))
    assert response.status_code == 409 and response.json() == LAST


@pytest.mark.parametrize("fields", [{"disabled": True}, {"is_active": False}])
def test_an_inactive_or_disabled_super_admin_does_not_count(client: TestClient, db_session, make_user, fields):
    admin = make_user()
    make_user(**fields)  # can't log in, so can't act as a super admin
    auth = _auth(client, db_session, admin)
    assert _set_role(client, auth, admin, UserRole.USER).json() == LAST
    assert _delete_me(client, auth).json() == LAST


def test_other_people_are_unaffected(client: TestClient, db_session, make_user):
    admin = make_user()
    user, org_admin = make_user(UserRole.USER), make_user(UserRole.ORG_ADMIN)
    auth = _auth(client, db_session, admin)
    assert _set_role(client, auth, org_admin, UserRole.USER).status_code == 200
    assert _set_role(client, auth, user, UserRole.ORG_ADMIN).status_code == 200
    assert _delete_me(client, _auth(client, db_session, user)).status_code == 202
    assert _set_role(client, auth, uuid.uuid4(), UserRole.USER).status_code == 404


# --- races: real concurrent requests, the window held open after the check ---


def _hold_the_window_open(monkeypatch) -> None:
    from app.users import routes

    real = routes.ensure_not_last_super_admin

    def slow_check(db, user_id):
        real(db, user_id)
        time.sleep(0.5)  # both requests have checked before either commits, without the lock

    monkeypatch.setattr(routes, "ensure_not_last_super_admin", slow_check)


def _at_once(*calls) -> list[int]:
    statuses: list[int] = [0] * len(calls)

    def run(index: int) -> None:
        statuses[index] = calls[index]().status_code

    threads = [threading.Thread(target=run, args=(i,)) for i in range(len(calls))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    return statuses


def test_two_super_admins_demoting_each_other_at_once_leave_one(db_session, make_user, monkeypatch, test_settings):
    from app.main import app

    # Without `with`: a TestClient context runs the lifespan, whose shutdown disposes the pools.
    first, second = make_user(), make_user()
    first_auth, second_auth = _auth(TestClient(app), db_session, first), _auth(TestClient(app), db_session, second)
    _hold_the_window_open(monkeypatch)

    statuses = _at_once(
        lambda: _set_role(TestClient(app), first_auth, second, UserRole.USER),
        lambda: _set_role(TestClient(app), second_auth, first, UserRole.USER),
    )
    # One wins; the other is refused (409, or 401 if its own demotion already voided its token).
    assert statuses.count(200) == 1 and set(statuses) - {200} <= {401, 409}, statuses
    assert len(_super_admins(db_session)) == 1


def test_two_super_admins_deleting_their_accounts_at_once_leave_one(db_session, make_user, monkeypatch, test_settings):
    from app.main import app

    first, second = make_user(), make_user()
    first_auth, second_auth = _auth(TestClient(app), db_session, first), _auth(TestClient(app), db_session, second)
    _hold_the_window_open(monkeypatch)

    statuses = _at_once(lambda: _delete_me(TestClient(app), first_auth), lambda: _delete_me(TestClient(app), second_auth))
    assert sorted(statuses) == [202, 409], statuses
    assert len(_super_admins(db_session)) == 1
