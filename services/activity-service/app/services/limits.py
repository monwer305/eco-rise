"""Light limits on logging, and Idempotency-Key handling for POST /activities/log.

The limits are deliberately gentle (docs/product.md: trust is light). They keep a habit counted
as a habit, not a burst of taps, so the shared "together" numbers stay believable:

- ``daily_limit``: how many times one person can log an activity per UTC day.
- ``cooldown_seconds``: the minimum time between two logs of it by the same person.

Both are optional per activity (NULL = no limit). A refused log is a 429 with a specific code
(``daily_limit_reached`` / ``cooldown_active``), a kind message and ``Retry-After``.

Idempotency: a client sends ``Idempotency-Key`` (any string up to 255 printable characters,
typically a UUID it made before the first attempt). A retry with the same key returns the first
submission instead of counting twice; the same key with a different request is a 409.

Checks and the insert run under a per-user transaction lock, so two parallel requests from one
person can't both pass a limit or both use one key.
"""

from __future__ import annotations

import math
import re
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.errors import api_error

from app.core.security import GENERIC_AUTH_ERROR
from app.models.activity import Activity
from app.models.deleted_user import DeletedUser
from app.models.user_activity import UserActivity

IDEMPOTENCY_HEADER = "Idempotency-Key"
_KEY_PATTERN = re.compile(r"^[\x21-\x7e]{1,255}$")  # printable ASCII, no spaces


def parse_idempotency_key(value: str | None) -> str | None:
    """The header's value, or None when absent; 400 when it isn't a usable key."""
    if value is None:
        return None
    if not _KEY_PATTERN.match(value):
        raise api_error(
            400,
            "invalid_idempotency_key",
            f"{IDEMPOTENCY_HEADER} must be 1-255 printable characters without spaces",
        )
    return value


async def lock_user_logs(session: AsyncSession, user_id: UUID) -> None:
    """Serialise one person's logs until the transaction ends (cheap: people don't log in parallel)."""
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"activity-log:{user_id}"}
    )


async def lock_live_user(session: AsyncSession, user_id: UUID) -> None:
    """Take the per-user lock, then refuse a deleted account (ADR 0007, known issues #11, #35).

    Every write keyed by the person goes through this. Its token check may have passed just
    before the account was deleted; the deletion writes the tombstone under the same lock, so
    once we hold it either the deletion hasn't run (and will remove what we write) or it has and
    we see the tombstone. The refusal is the generic auth error: never "account deleted".
    """
    await lock_user_logs(session, user_id)
    if await session.get(DeletedUser, user_id) is not None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_ERROR)


async def find_replay(
    session: AsyncSession, user_id: UUID, key: str, request_fingerprint: dict[str, Any]
) -> UserActivity | None:
    """The submission this key already created, if any; 409 if it was for a different request."""
    existing = (
        await session.execute(
            select(UserActivity).where(
                UserActivity.user_id == user_id, UserActivity.idempotency_key == key
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        return None
    if fingerprint(existing) != request_fingerprint:
        raise api_error(
            409,
            "idempotency_key_reused",
            f"This {IDEMPOTENCY_HEADER} was already used for a different log; use a new key",
        )
    return existing


def fingerprint(source: UserActivity | dict[str, Any]) -> dict[str, Any]:
    """What makes two log requests 'the same request' for idempotency."""
    get = source.get if isinstance(source, dict) else lambda k: getattr(source, k)
    return {
        "activity_id": str(get("activity_id")),
        "attributes": get("attributes") or None,
        "notes": get("notes") or None,
        "proof_url": get("proof_url") or None,
    }


def _seconds_until(moment: datetime, now: datetime) -> int:
    return max(1, math.ceil((moment - now).total_seconds()))


async def check_limits(
    session: AsyncSession, activity: Activity, user_id: UUID, now: datetime | None = None
) -> None:
    """Raise a 429 if this person can't log this activity again yet."""
    if activity.daily_limit is None and not activity.cooldown_seconds:
        return
    now = now or datetime.now(UTC)
    mine = (UserActivity.user_id == user_id, UserActivity.activity_id == activity.id)

    if activity.cooldown_seconds:
        last = (await session.execute(select(func.max(UserActivity.created_at)).where(*mine))).scalar()
        if last is not None:
            ready_at = last + timedelta(seconds=activity.cooldown_seconds)
            if now < ready_at:
                wait = _seconds_until(ready_at, now)
                raise api_error(
                    429,
                    "cooldown_active",
                    f"You logged this a moment ago. Thanks! You can log it again in {_human(wait)}.",
                    headers={"Retry-After": str(wait)},
                )

    if activity.daily_limit is not None:
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        today = (
            await session.execute(
                select(func.count())  # pylint: disable=not-callable
                .select_from(UserActivity)
                .where(*mine, UserActivity.created_at >= day_start)
            )
        ).scalar_one()
        if today >= activity.daily_limit:
            wait = _seconds_until(day_start + timedelta(days=1), now)
            times = "once" if activity.daily_limit == 1 else f"{activity.daily_limit} times"
            raise api_error(
                429,
                "daily_limit_reached",
                f"You've logged this {times} today, which is all that counts for one day. "
                "Thank you! It resets at midnight UTC.",
                headers={"Retry-After": str(wait)},
            )


def _human(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds} seconds"
    minutes = math.ceil(seconds / 60)
    if minutes < 60:
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    hours = math.ceil(minutes / 60)
    return f"{hours} hour{'s' if hours != 1 else ''}"
