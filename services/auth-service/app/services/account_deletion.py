"""Account deletion (ADR 0007): delete a person here at once, then everywhere else.

``delete_account`` deletes the user row (refresh tokens cascade), keeps their audit events with
the personal fields cleared, and adds a row to the ``account_deletions`` outbox, all in the
caller's transaction. The outbox is then worked off right after the request (a background task)
and, as a safety net, by a worker that runs every ACCOUNT_DELETION_POLL_SECONDS: it asks
every service in ``eco_common.personal_data`` that ``deletes`` to delete the person's data
(``DELETE /internal/users/{id}``, with ``X-Internal-Secret``), and deletes their profile pictures
from object storage (everything under ``avatars/<user_id>/``, ADR 0009). Each step has a row in
``account_deletion_steps`` (ADR 0012); a step runs once the steps in its ``after`` are done
(leaderboard after activity, so no award still in activity's outbox can reach the leaderboard
afterwards), and independent steps go on when another fails. The endpoints are idempotent, so
asking twice is harmless. A row is deleted once every registered step is done; a failure is
retried with a growing delay. Rows are claimed one at a
time with SKIP LOCKED and committed one at a time, so several replicas can run the worker, a
row is locked only while its own calls run, and one row's failure never undoes another's progress.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from uuid import UUID

import httpx
from prometheus_client import Counter, Gauge
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from eco_common.personal_data import AUTH_LOCAL_STEPS, deleting_services
from eco_common.request_id import request_id_headers
from app.config_utils import ConfigMapper
from app.db import get_db
from app.logging_config import get_logger
from app.models import AccountDeletion, AccountDeletionStep, AuditEvent, User, utcnow
from app.services import avatar_storage

log = get_logger(__name__)

INTERNAL_USERS_PATH = "/internal/users/{user_id}"

PENDING = Gauge(
    "ecorise_account_deletions_pending",
    "Deleted accounts whose data is not deleted everywhere yet (activity, leaderboard, profile pictures).",
)
OLDEST_AGE = Gauge(
    "ecorise_account_deletions_oldest_age_seconds",
    "Age of the oldest account deletion still waiting in the outbox (0 when empty).",
)
REQUESTED = Counter("ecorise_account_deletions_requested_total", "Accounts deleted by their owner.")
ATTEMPTS = Counter(
    "ecorise_account_deletion_attempts_total",
    "Calls to other services to delete a person's data, by service and result.",
    ["service", "result"],  # service: a deletion step (activity, leaderboard, avatar); result: done, failed
)
STEPS_PENDING = Gauge(
    "ecorise_account_deletion_steps_pending",
    "Account deletions with this step not done yet.",
    ["step"],  # the registered steps only (bounded)
)

# Every registered step, local ones first (they depend on nothing); only these count for completion.
STEPS: tuple[str, ...] = AUTH_LOCAL_STEPS + tuple(service.step for service in deleting_services())
_AFTER: dict[str, tuple[str, ...]] = {service.step: service.after for service in deleting_services()}
# The per-step columns of account_deletions, written too until a later migration drops them.
LEGACY_COLUMNS: dict[str, str] = {
    "activity": "activity_done_at",
    "leaderboard": "leaderboard_done_at",
    "avatar": "avatar_done_at",
}
MAX_ERROR_LENGTH = 500

# The longest growth of the retry delay: 2**30 polls is far past any cap, and never overflows.
MAX_BACKOFF_EXPONENT = 30
# How long shutdown waits for a pass that is already running (it can't be interrupted).
STOP_TIMEOUT_SECONDS = 15.0

_worker_task: asyncio.Task[None] | None = None
_current_pass: asyncio.Future[int] | None = None


def _http_client() -> httpx.Client:
    """Its own function so tests can swap the transport (they never call real services)."""
    return httpx.Client(timeout=ConfigMapper.get().ACCOUNT_DELETION_TIMEOUT_SECONDS)


def _session():
    """A session that commits on exit."""
    return get_db(ConfigMapper.get().database_uri)


def delete_account(db: Session, user: User) -> None:
    """Delete the account and queue the deletion of its data elsewhere (the caller commits).

    Audit events stay, so security history remains countable, but nothing in them points at
    the person any more: id, email, IP address and user agent are cleared.
    """
    user_id = user.id
    db.query(AuditEvent).filter(
        or_(AuditEvent.principal_id == user_id, AuditEvent.principal_email == user.email)
    ).update(
        {
            AuditEvent.principal_id: None,
            AuditEvent.principal_email: None,
            AuditEvent.ip_address: None,
            AuditEvent.user_agent: None,
        },
        synchronize_session=False,
    )
    # No picture and no storage configured: nothing can be in storage for them.
    nothing_stored = user.avatar_url is None and avatar_storage.get_avatar_storage() is None
    db.delete(user)
    deletion = AccountDeletion(user_id=user_id)
    deletion.steps = [AccountDeletionStep(user_id=user_id, step=step, attempts=0) for step in STEPS]
    if nothing_stored:
        _mark_done(deletion, _step_row(deletion, "avatar"), utcnow())
    db.add(deletion)
    REQUESTED.inc()


def _retry_delay(attempts: int) -> float:
    settings = ConfigMapper.get()
    exponent = min(max(attempts - 1, 0), MAX_BACKOFF_EXPONENT)
    return min(
        settings.ACCOUNT_DELETION_POLL_SECONDS * 2**exponent,
        settings.ACCOUNT_DELETION_RETRY_MAX_SECONDS,
    )


class StepFailed(RuntimeError):
    """A step that didn't succeed; its message never holds a response body or a URL."""


def _ask(client: httpx.Client, step: str, base_url: str | None, user_id: UUID) -> None:
    """Ask one service to delete the person's data; raises unless it answered 2xx.

    404 (no such endpoint) and 401/403 (refused secret) are failures, never "nothing to delete".
    """
    if not base_url:
        raise StepFailed(f"{step} service URL is not configured")
    settings = ConfigMapper.get()
    response = client.delete(
        base_url.rstrip("/") + INTERNAL_USERS_PATH.format(user_id=user_id),
        headers={"X-Internal-Secret": settings.INTERNAL_SECRET, **request_id_headers()},
    )
    if not response.is_success:
        raise StepFailed(f"{step} service answered {response.status_code}")


def _delete_avatar(user_id: UUID) -> None:
    """Delete every picture of the person (the prefix, so leftovers of failed replacements too)."""
    storage = avatar_storage.get_avatar_storage()
    if storage is None:
        raise StepFailed("avatar storage is not configured")
    storage.delete_prefix(avatar_storage.user_prefix(user_id))


def _error_text(step: str, exc: Exception) -> str:
    """``<Type>: <what failed>``, from our own fixed messages only (no body, URL or secret)."""
    if isinstance(exc, (StepFailed, avatar_storage.StorageUnavailable)):
        detail = str(exc)
    elif isinstance(exc, httpx.HTTPError):
        detail = f"{step} service did not answer"
    else:
        detail = f"{step} step failed"
    return f"{type(exc).__name__}: {detail}"[:MAX_ERROR_LENGTH]


def _step_row(deletion: AccountDeletion, step: str) -> AccountDeletionStep:
    return next(row for row in deletion.steps if row.step == step)


def _mark_done(deletion: AccountDeletion, row: AccountDeletionStep, now) -> None:
    row.done_at = now
    row.last_error = None
    if row.step in LEGACY_COLUMNS:
        setattr(deletion, LEGACY_COLUMNS[row.step], now)


def _reconcile(deletion: AccountDeletion) -> None:
    """Give the row every registered step, and agree with the per-step columns both ways.

    A step added to the registry later reaches deletions still pending; a row written by an
    older replica (columns only) keeps the steps it had done.
    """
    have = {row.step: row for row in deletion.steps}
    for step in STEPS:
        if step not in have:
            have[step] = AccountDeletionStep(user_id=deletion.user_id, step=step, attempts=0)
            deletion.steps.append(have[step])
        column = LEGACY_COLUMNS.get(step)
        if column is None:
            continue
        row, legacy = have[step], getattr(deletion, column)
        if row.done_at is None and legacy is not None:
            row.done_at = legacy
        elif row.done_at is not None and legacy is None:
            setattr(deletion, column, row.done_at)


def _run_step(client: httpx.Client, deletion: AccountDeletion, step: str) -> None:
    if step == "avatar":
        _delete_avatar(deletion.user_id)
        return
    base_url = getattr(ConfigMapper.get(), next(s.url_setting for s in deleting_services() if s.step == step), None)
    _ask(client, step, base_url, deletion.user_id)


def _work_on(client: httpx.Client, deletion: AccountDeletion, now) -> str | None:
    """Take one deletion as far as it goes. Returns None once every registered step is done,
    else the first failure's error text (a step waiting for another counts as not done)."""
    _reconcile(deletion)
    done = {row.step for row in deletion.steps if row.done_at is not None}
    first_error: str | None = None
    for step in STEPS:
        if step in done or not set(_AFTER.get(step, ())) <= done:
            continue
        row = _step_row(deletion, step)
        row.attempts += 1
        row.last_attempt_at = now
        try:
            _run_step(client, deletion, step)
        except Exception as exc:  # pylint: disable=broad-except
            ATTEMPTS.labels(step, "failed").inc()
            row.last_error = _error_text(step, exc)
            first_error = first_error or row.last_error
            log.warning("Account deletion step failed", extra={"user_id": str(deletion.user_id), "step": step})
        else:
            ATTEMPTS.labels(step, "done").inc()
            _mark_done(deletion, row, now)
            done.add(step)
    if set(STEPS) <= done:
        return None
    return first_error or "StepFailed: waiting for an earlier step"


def _claim(db: Session, now, user_id: UUID | None, skip: set[UUID]) -> AccountDeletion | None:
    query = (
        select(AccountDeletion)
        .where(AccountDeletion.next_attempt_at <= now)
        .order_by(AccountDeletion.next_attempt_at)
        .limit(1)
        # Another replica's worker skips the row this one is working on, instead of waiting.
        .with_for_update(skip_locked=True)
    )
    if user_id is not None:
        query = query.where(AccountDeletion.user_id == user_id)
    if skip:
        query = query.where(AccountDeletion.user_id.not_in(skip))
    return db.scalars(query).first()


def _record_failure(deletion: AccountDeletion, error: str, now) -> None:
    deletion.attempts += 1
    delay = _retry_delay(deletion.attempts)
    deletion.next_attempt_at = now + timedelta(seconds=delay)
    deletion.last_error = error[:MAX_ERROR_LENGTH]
    log.warning(
        "Account data not deleted everywhere yet, will retry",
        extra={
            "user_id": str(deletion.user_id),
            "attempts": deletion.attempts,
            "retry_in_seconds": delay,
            "error": deletion.last_error,
        },
    )


def process_due_deletions(
    db: Session, client: httpx.Client, *, user_id: UUID | None = None, limit: int | None = None
) -> int:
    """Work off the deletions that are due (or just one, by user id). Returns how many finished.

    Commits after each row: a finished row is deleted; any other keeps the steps that succeeded
    and gets its next attempt time. Nothing that goes wrong with one row stops the others.
    """
    settings = ConfigMapper.get()
    now = utcnow()
    finished = 0
    seen: set[UUID] = set()
    for _ in range(limit or settings.ACCOUNT_DELETION_BATCH_SIZE):
        deletion = _claim(db, now, user_id, seen)
        if deletion is None:
            break
        seen.add(deletion.user_id)
        try:
            error = _work_on(client, deletion, now)
            if error is not None:
                _record_failure(deletion, error, now)
            else:
                db.delete(deletion)  # its steps cascade in the database
                finished += 1
                log.info("Account data deleted everywhere", extra={"user_id": str(deletion.user_id)})
            db.commit()
        except Exception as exc:  # pylint: disable=broad-except
            # The database itself failed for this row: undo just this row, go on with the next.
            db.rollback()
            log.error(
                "Account deletion outbox row could not be saved",
                extra={"user_id": str(deletion.user_id), "error": type(exc).__name__},
            )
    return finished


def refresh_metrics(db: Session) -> None:
    """Update the backlog gauges (alerting watches the oldest deletion's age)."""
    count, oldest = db.execute(
        select(func.count(), func.min(AccountDeletion.requested_at))  # pylint: disable=not-callable
    ).one()
    PENDING.set(count)
    OLDEST_AGE.set((utcnow() - oldest).total_seconds() if oldest else 0)
    for step in STEPS:
        done = (
            select(AccountDeletionStep.user_id)
            .where(AccountDeletionStep.user_id == AccountDeletion.user_id)
            .where(AccountDeletionStep.step == step)
            .where(AccountDeletionStep.done_at.is_not(None))
        )
        # A row with no step row yet (written by an older replica) counts as pending too.
        pending = db.scalar(select(func.count()).select_from(AccountDeletion).where(~done.exists()))  # pylint: disable=not-callable
        STEPS_PENDING.labels(step).set(pending or 0)


def process_deletion_now(user_id: UUID) -> None:
    """Background task after a deletion: try it right away (the worker is the safety net)."""
    try:
        with _http_client() as client, _session() as db:
            process_due_deletions(db, client, user_id=user_id)
    except Exception as exc:  # pylint: disable=broad-except
        log.warning("Immediate account data deletion failed", extra={"user_id": str(user_id), "error": type(exc).__name__})


def run_once() -> int:
    """One worker pass: due deletions, then the gauges."""
    with _http_client() as client, _session() as db:
        finished = process_due_deletions(db, client)
    with _session() as db:
        refresh_metrics(db)
    return finished


async def _run_worker() -> None:
    global _current_pass
    settings = ConfigMapper.get()
    while True:
        try:
            # Shielded: cancelling the worker must not abandon a pass mid-way (see stop_deletion_worker).
            _current_pass = asyncio.ensure_future(asyncio.to_thread(run_once))
            finished = await asyncio.shield(_current_pass)
            if finished:
                log.info("Finished account deletions from the outbox", extra={"count": finished})
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # pylint: disable=broad-except
            log.error("Account deletion outbox run failed", extra={"error": type(exc).__name__})
        await asyncio.sleep(settings.ACCOUNT_DELETION_POLL_SECONDS)


def start_deletion_worker() -> None:
    global _worker_task
    if not ConfigMapper.get().ACCOUNT_DELETION_WORKER_ENABLED:
        return
    if _worker_task is None or _worker_task.done():
        _worker_task = asyncio.create_task(_run_worker())


async def stop_deletion_worker() -> None:
    """Stop the loop, then give a pass already running (in its thread) up to
    STOP_TIMEOUT_SECONDS to finish before the lifespan disposes the database pools. A pass cut
    short loses nothing: rows are committed one by one, and the calls are idempotent."""
    global _worker_task, _current_pass
    if _worker_task is not None:
        _worker_task.cancel()
        try:
            await _worker_task
        except asyncio.CancelledError:
            pass
        _worker_task = None
    if _current_pass is not None and not _current_pass.done():
        await asyncio.wait({_current_pass}, timeout=STOP_TIMEOUT_SECONDS)
    _current_pass = None
