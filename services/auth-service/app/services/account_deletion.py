"""Account deletion (ADR 0007): delete a person here at once, then everywhere else.

``delete_account`` deletes the user row (refresh tokens cascade), keeps their audit events with
the personal fields cleared, and adds a row to the ``account_deletions`` outbox, all in the
caller's transaction. The outbox is then worked off right after the request (a background task)
and, as a safety net, by a worker that runs every ACCOUNT_DELETION_POLL_SECONDS: it asks
activity-service, then leaderboard-service, to delete the person's data
(``DELETE /internal/users/{id}``, with ``X-Internal-Secret``). Activity goes first so that no
award still waiting in its outbox can reach the leaderboard after the leaderboard has deleted
the person. Both endpoints are idempotent, so asking twice is harmless. Independently of those
two, it deletes the person's profile pictures from object storage (everything under
``avatars/<user_id>/``, ADR 0009), so a storage outage neither blocks nor loses that part. A row
is deleted once all three are done; a failure is retried with a growing delay. Rows are claimed one at a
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

from eco_common.request_id import request_id_headers
from app.config_utils import ConfigMapper
from app.db import get_db
from app.logging_config import get_logger
from app.models import AccountDeletion, AuditEvent, User, utcnow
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
    ["service", "result"],  # service: activity, leaderboard, avatar; result: done, failed
)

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
    db.add(AccountDeletion(user_id=user_id, avatar_done_at=utcnow() if nothing_stored else None))
    REQUESTED.inc()


def _retry_delay(attempts: int) -> float:
    settings = ConfigMapper.get()
    exponent = min(max(attempts - 1, 0), MAX_BACKOFF_EXPONENT)
    return min(
        settings.ACCOUNT_DELETION_POLL_SECONDS * 2**exponent,
        settings.ACCOUNT_DELETION_RETRY_MAX_SECONDS,
    )


def _ask(client: httpx.Client, service: str, base_url: str | None, user_id: UUID) -> None:
    """Ask one service to delete the person's data; raises unless it answered 2xx."""
    if not base_url:
        raise RuntimeError(f"{service} service URL is not configured")
    settings = ConfigMapper.get()
    response = client.delete(
        base_url.rstrip("/") + INTERNAL_USERS_PATH.format(user_id=user_id),
        headers={"X-Internal-Secret": settings.INTERNAL_SECRET, **request_id_headers()},
    )
    if not response.is_success:
        raise RuntimeError(f"{service} service answered {response.status_code}")


def _delete_avatar(user_id: UUID) -> None:
    """Delete every picture of the person (the prefix, so leftovers of failed replacements too)."""
    storage = avatar_storage.get_avatar_storage()
    if storage is None:
        raise RuntimeError("avatar storage is not configured")
    storage.delete_prefix(avatar_storage.user_prefix(user_id))


def _work_on(client: httpx.Client, deletion: AccountDeletion) -> bool:
    """Take one deletion as far as it goes; True once every step is done.

    The picture step runs on its own (it has no order with the others); activity and
    leaderboard run in that order and stop at the first failure. Raises the first failure.
    """
    settings = ConfigMapper.get()
    avatar_error: Exception | None = None
    if deletion.avatar_done_at is None:
        try:
            _delete_avatar(deletion.user_id)
        except Exception as exc:  # pylint: disable=broad-except
            ATTEMPTS.labels("avatar", "failed").inc()
            avatar_error = exc
        else:
            ATTEMPTS.labels("avatar", "done").inc()
            deletion.avatar_done_at = utcnow()
    steps = (
        ("activity", settings.ACTIVITY_SERVICE_URL, "activity_done_at"),
        ("leaderboard", settings.LEADERBOARD_SERVICE_URL, "leaderboard_done_at"),
    )
    for service, base_url, done_column in steps:
        if getattr(deletion, done_column) is not None:
            continue
        try:
            _ask(client, service, base_url, deletion.user_id)
        except Exception:
            ATTEMPTS.labels(service, "failed").inc()
            raise
        ATTEMPTS.labels(service, "done").inc()
        setattr(deletion, done_column, utcnow())
    if avatar_error is not None:
        raise avatar_error
    return True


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


def _record_failure(deletion: AccountDeletion, exc: Exception, now) -> None:
    deletion.attempts += 1
    delay = _retry_delay(deletion.attempts)
    deletion.next_attempt_at = now + timedelta(seconds=delay)
    deletion.last_error = f"{type(exc).__name__}: {exc}"[:500]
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
            try:
                _work_on(client, deletion)
            except Exception as exc:  # pylint: disable=broad-except
                _record_failure(deletion, exc, now)
            else:
                db.delete(deletion)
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
