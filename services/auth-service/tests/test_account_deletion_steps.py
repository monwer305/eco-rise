"""Account deletion steps (ADR 0012): one row per step, driven by eco_common.personal_data."""

from __future__ import annotations

import logging
import re
import uuid
from pathlib import Path

import httpx
import pytest
from sqlalchemy import text

from eco_common.personal_data import AUTH_LOCAL_STEPS, PersonalDataService, deleting_services
from app.models import AccountDeletion, AccountDeletionStep, utcnow
from app.services import account_deletion

V9 = Path(__file__).resolve().parents[1] / "db" / "migrations" / "V9__account_deletion_steps.sql"


def _old_style(db_session, **columns) -> uuid.UUID:
    """A row as code before V9 wrote it: per-step columns, no step rows."""
    user_id = uuid.uuid4()
    db_session.add(AccountDeletion(user_id=user_id, **columns))
    db_session.commit()
    return user_id


def _run(db_session) -> int:
    with account_deletion._http_client() as http:
        finished = account_deletion.process_due_deletions(db_session, http)
    db_session.commit()
    db_session.expire_all()
    return finished


def _steps(db_session, user_id: uuid.UUID) -> dict[str, AccountDeletionStep]:
    rows = db_session.query(AccountDeletionStep).filter(AccountDeletionStep.user_id == user_id)
    return {row.step: row for row in rows}


def _hosts(downstream_services) -> list[str]:
    return [r.url.host for r in downstream_services.requests]


def test_delete_account_writes_one_step_per_deleting_service_and_local_step(db_session, avatar_store):
    from app.models import User

    user = User(email=f"s_{uuid.uuid4().hex}@example.com", password_hash="x")
    db_session.add(user)
    db_session.commit()
    account_deletion.delete_account(db_session, user)
    db_session.commit()
    expected = {s.step for s in deleting_services()} | set(AUTH_LOCAL_STEPS)
    assert set(_steps(db_session, user.id)) == expected


def test_v9_backfill_keeps_steps_done_before_the_migration(db_session):
    done = utcnow()
    user_id = _old_style(db_session, activity_done_at=done, avatar_done_at=done)
    backfill = re.search(r"INSERT INTO account_deletion_steps.*?;", V9.read_text(), re.S).group(0)
    db_session.execute(text(backfill))
    db_session.execute(text(backfill))  # re-runnable (the migration dropping the columns repeats it)
    db_session.commit()
    steps = _steps(db_session, user_id)
    assert {k: v.done_at is not None for k, v in steps.items()} == {
        "activity": True,
        "leaderboard": False,
        "avatar": True,
    }


def test_a_row_written_by_old_code_keeps_its_done_steps(db_session, downstream_services):
    user_id = _old_style(db_session, activity_done_at=utcnow(), avatar_done_at=utcnow())
    downstream_services.handler = lambda r: httpx.Response(503)
    assert _run(db_session) == 0
    assert _hosts(downstream_services) == ["leaderboard.test"]  # activity isn't asked again
    steps = _steps(db_session, user_id)
    assert steps["activity"].done_at is not None and steps["activity"].attempts == 0
    assert steps["leaderboard"].attempts == 1 and steps["leaderboard"].done_at is None


def test_leaderboard_waits_for_activity_and_the_picture_step_goes_on(db_session, downstream_services, avatar_store):
    avatar_store.objects["avatars/x"] = (b"", "image/webp")
    user_id = _old_style(db_session)
    avatar_store.objects[f"avatars/{user_id}/a.webp"] = (b"", "image/webp")
    downstream_services.handler = lambda r: httpx.Response(503)
    assert _run(db_session) == 0
    assert _hosts(downstream_services) == ["activity.test"]
    steps = _steps(db_session, user_id)
    assert steps["activity"].last_error == "StepFailed: activity service answered 503"
    assert steps["leaderboard"].attempts == 0
    assert steps["avatar"].done_at is not None  # independent of the failure
    assert list(avatar_store.objects) == ["avatars/x"]
    row = db_session.get(AccountDeletion, user_id)
    assert row.last_error == "StepFailed: activity service answered 503" and row.avatar_done_at is not None
    assert row.attempts == 1 and row.next_attempt_at > utcnow()  # the parent row backs off


@pytest.mark.parametrize("status", [404, 401, 403, 302])
def test_only_2xx_counts_as_done(db_session, downstream_services, status):
    user_id = _old_style(db_session)
    downstream_services.handler = lambda r: httpx.Response(status)
    assert _run(db_session) == 0
    steps = _steps(db_session, user_id)
    assert steps["activity"].done_at is None
    assert steps["activity"].last_error == f"StepFailed: activity service answered {status}"
    assert db_session.get(AccountDeletion, user_id).activity_done_at is None


def test_a_step_added_later_reaches_pending_deletions(db_session, downstream_services, monkeypatch):
    user_id = _old_style(db_session, activity_done_at=utcnow(), leaderboard_done_at=utcnow(), avatar_done_at=utcnow())
    new = PersonalDataService("notification", "ACTIVITY_SERVICE_URL", "/n/me/export", "notifications", deletes=True)
    services = deleting_services() + (new,)
    monkeypatch.setattr(account_deletion, "deleting_services", lambda: services)
    monkeypatch.setattr(account_deletion, "STEPS", account_deletion.STEPS + ("notification",))
    downstream_services.handler = lambda r: httpx.Response(503)

    assert _run(db_session) == 0  # not finished without the new step
    assert len(downstream_services.requests) == 1
    assert _steps(db_session, user_id)["notification"].attempts == 1

    db_session.query(AccountDeletion).update({AccountDeletion.next_attempt_at: utcnow()})
    db_session.commit()
    downstream_services.handler = lambda r: httpx.Response(204)
    assert _run(db_session) == 1
    assert db_session.query(AccountDeletionStep).count() == 0  # cascaded with the row


def test_a_removed_steps_rows_are_ignored(db_session, downstream_services):
    user_id = _old_style(db_session, avatar_done_at=utcnow())
    db_session.add(AccountDeletionStep(user_id=user_id, step="retired", attempts=3))
    db_session.commit()
    downstream_services.handler = lambda r: httpx.Response(204)
    assert _run(db_session) == 1
    assert db_session.get(AccountDeletion, user_id) is None


def test_step_rows_and_old_columns_agree_both_ways(db_session, downstream_services):
    """An older replica (columns only) or a rollback sees what the new code did, and the reverse."""
    user_id = _old_style(db_session, leaderboard_done_at=None)
    db_session.add(AccountDeletionStep(user_id=user_id, step="avatar", attempts=1, done_at=utcnow()))
    db_session.commit()
    downstream_services.handler = lambda r: httpx.Response(204 if "activity" in r.url.host else 503)
    assert _run(db_session) == 0
    row = db_session.get(AccountDeletion, user_id)
    steps = _steps(db_session, user_id)
    assert row.avatar_done_at == steps["avatar"].done_at  # step row -> column
    assert row.activity_done_at is not None and row.activity_done_at == steps["activity"].done_at  # and back
    assert row.leaderboard_done_at is None and steps["leaderboard"].done_at is None


def test_errors_never_hold_a_response_body(db_session, downstream_services, caplog):
    user_id = _old_style(db_session, avatar_done_at=utcnow())
    body = "secret-body person@example.com"
    downstream_services.handler = lambda r: httpx.Response(500, text=body)
    with caplog.at_level(logging.INFO):
        _run(db_session)
    step = _steps(db_session, user_id)["activity"]
    assert step.last_error == "StepFailed: activity service answered 500"
    assert body not in db_session.get(AccountDeletion, user_id).last_error
    assert body not in caplog.text
    failed = [r for r in caplog.records if r.getMessage() == "Account deletion step failed"]
    assert [(r.user_id, r.step) for r in failed] == [(str(user_id), "activity")]


def test_an_unreachable_service_is_named_without_the_exception_text(db_session, downstream_services):
    user_id = _old_style(db_session, avatar_done_at=utcnow())
    assert _run(db_session) == 0  # default: unreachable
    assert _steps(db_session, user_id)["activity"].last_error == "ConnectError: activity service did not answer"


def test_steps_pending_gauge_counts_each_registered_step(db_session, downstream_services):
    _old_style(db_session, avatar_done_at=utcnow())  # no step rows yet: counts as pending
    done_activity = _old_style(db_session, avatar_done_at=utcnow())
    db_session.add(AccountDeletionStep(user_id=done_activity, step="activity", attempts=1, done_at=utcnow()))
    db_session.add(AccountDeletionStep(user_id=done_activity, step="avatar", attempts=1, done_at=utcnow()))
    db_session.commit()
    account_deletion.refresh_metrics(db_session)
    pending = {s: account_deletion.STEPS_PENDING.labels(s)._value.get() for s in account_deletion.STEPS}
    assert pending == {"avatar": 1, "activity": 1, "leaderboard": 2}
