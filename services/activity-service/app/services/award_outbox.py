"""Transactional outbox for leaderboard awards.

A submission's award is written to `award_outbox` in the same transaction as the submission
(`enqueue_award`), so it is saved exactly when the submission is. Delivery happens afterwards:
right after the request (a background task) and, as a safety net, from a worker that runs every
OUTBOX_POLL_SECONDS. A delivered award's row is deleted; a failed one is retried with a growing
delay. The leaderboard ignores repeats of an event id, so delivering twice is harmless, which
also makes it safe to run several replicas (rows are claimed with SKIP LOCKED).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from uuid import UUID

from eco_common.request_id import current_request_id
from prometheus_client import Counter, Gauge
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config_utils import ConfigMapper
from app.db import get_db
from app.logging_config import get_logger
from app.models.award_outbox import AwardOutbox
from app.models.base import utcnow
from app.models.user_activity import UserActivity
from app.services import leaderboard_client, message_bus

log = get_logger(__name__)

_worker_task: asyncio.Task[None] | None = None

PENDING = Gauge("ecorise_award_outbox_pending", "Awards waiting in the outbox to reach the leaderboard.")
OLDEST_AGE = Gauge(
    "ecorise_award_outbox_oldest_age_seconds",
    "Age of the oldest award still waiting in the outbox (0 when empty).",
)
DELIVERIES = Counter(
    "ecorise_award_deliveries_total", "Award delivery attempts, by result.", ["result"]  # delivered, failed
)


def _session():
    """A session that commits on exit. Its own function so tests can use their database."""
    return get_db(ConfigMapper.get().DATABASE_URL)


def enqueue_award(session: AsyncSession, submission: UserActivity) -> None:
    """Add the submission's award to the outbox (same transaction).

    Every submission is sent, also with 0 points: the leaderboard/community service counts it
    in the shared numbers ("214 people biked today") and adds its impact to everyone's total.
    The request id is kept so the worker can send it later as the event's correlation_id.
    """
    session.add(
        AwardOutbox(
            submission_id=submission.id,
            user_id=submission.user_id,
            activity_id=submission.activity_id,
            points=max(submission.earned_points or 0, 0),
            impact=submission.impact or None,
            occurred_at=submission.created_at,
            correlation_id=current_request_id(),
        )
    )


async def _send(award: AwardOutbox, done_at: datetime | None) -> None:
    """Deliver one award; raises on any failure. done_at comes from the submission."""
    settings = ConfigMapper.get()
    if settings.RABBITMQ_URL:
        await message_bus.publish_activity_logged(
            event_id=str(award.submission_id),
            user_id=str(award.user_id),
            activity_id=str(award.activity_id),
            points=award.points,
            impact=award.impact or {},
            occurred_at=award.occurred_at,
            correlation_id=award.correlation_id,
            done_at=done_at,
        )
    else:
        # The HTTP body is frozen (ADR 0010): no correlation_id or done_at there.
        await leaderboard_client.get_leaderboard_client().award_points(
            event_id=str(award.submission_id),
            user_id=str(award.user_id),
            activity_id=str(award.activity_id),
            points=award.points,
            impact=award.impact or {},
            occurred_at=award.occurred_at.isoformat(),
        )


# The longest growth of the retry delay: 2**30 polls is far past any cap, and never overflows.
MAX_BACKOFF_EXPONENT = 30


def _retry_delay(attempts: int) -> float:
    settings = ConfigMapper.get()
    exponent = min(max(attempts - 1, 0), MAX_BACKOFF_EXPONENT)
    return min(settings.OUTBOX_POLL_SECONDS * 2**exponent, settings.OUTBOX_RETRY_MAX_SECONDS)


async def deliver_pending(
    session: AsyncSession, *, submission_id: UUID | None = None, limit: int | None = None
) -> int:
    """Send awards that are due (or just one, by submission id). Returns how many were delivered.

    The caller commits: delivered rows are deleted, failed ones get their next attempt time.
    """
    settings = ConfigMapper.get()
    now = utcnow()
    query = (
        # done_at is read from the submission, which never changes (and always exists: foreign key).
        select(AwardOutbox, UserActivity.done_at)
        .join(UserActivity, UserActivity.id == AwardOutbox.submission_id)
        .where(AwardOutbox.next_attempt_at <= now)
        .order_by(AwardOutbox.next_attempt_at)
        .limit(limit or settings.OUTBOX_BATCH_SIZE)
        # Another replica's worker skips rows this one is sending, instead of waiting.
        .with_for_update(skip_locked=True, of=AwardOutbox)
    )
    if submission_id is not None:
        query = query.where(AwardOutbox.submission_id == submission_id)

    delivered = 0
    for award, done_at in (await session.execute(query)).all():
        try:
            await _send(award, done_at)
        except Exception as exc:  # pylint: disable=broad-except
            award.attempts += 1
            delay = _retry_delay(award.attempts)
            award.next_attempt_at = now + timedelta(seconds=delay)
            award.last_error = f"{type(exc).__name__}: {exc}"[:500]
            DELIVERIES.labels("failed").inc()
            log.warning(
                "Award not delivered, will retry",
                extra={
                    "submission_id": str(award.submission_id),
                    "attempts": award.attempts,
                    "retry_in_seconds": delay,
                    "error": award.last_error,
                },
            )
        else:
            await session.delete(award)
            delivered += 1
            DELIVERIES.labels("delivered").inc()
    return delivered


async def refresh_outbox_metrics(session: AsyncSession) -> None:
    """Update the backlog gauges (alerting watches the oldest award's age)."""
    count, oldest = (
        await session.execute(
            select(func.count(), func.min(AwardOutbox.created_at))  # pylint: disable=not-callable
        )
    ).one()
    PENDING.set(count)
    OLDEST_AGE.set((utcnow() - oldest).total_seconds() if oldest else 0)


async def deliver_award_now(submission_id: UUID) -> None:
    """Background task after a submission: try its award right away (the worker is the net)."""
    try:
        async with _session() as session:
            await deliver_pending(session, submission_id=submission_id)
    except Exception as exc:  # pylint: disable=broad-except
        # The award stays in the outbox; the worker will send it.
        log.warning(
            "Immediate award delivery failed",
            extra={"submission_id": str(submission_id), "error": str(exc)},
        )


async def _run_worker() -> None:
    settings = ConfigMapper.get()
    while True:
        try:
            async with _session() as session:
                delivered = await deliver_pending(session)
            async with _session() as session:
                await refresh_outbox_metrics(session)
            if delivered:
                log.info("Delivered awards from the outbox", extra={"count": delivered})
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # pylint: disable=broad-except
            log.error("Award outbox run failed", extra={"error": str(exc)})
        await asyncio.sleep(settings.OUTBOX_POLL_SECONDS)


def start_outbox_worker() -> None:
    global _worker_task
    if not ConfigMapper.get().OUTBOX_WORKER_ENABLED:
        return
    if _worker_task is None or _worker_task.done():
        _worker_task = asyncio.create_task(_run_worker())


async def stop_outbox_worker() -> None:
    global _worker_task
    if _worker_task is not None:
        _worker_task.cancel()
        try:
            await _worker_task
        except asyncio.CancelledError:
            pass
        _worker_task = None
