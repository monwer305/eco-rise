"""User submission endpoints."""

from __future__ import annotations

import datetime as dt
from typing import Any, Sequence
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.enums import IMPACT_METRICS
from eco_common.idempotency import IDEMPOTENCY_HEADER, REPLAYED_HEADER, parse_idempotency_key
from eco_common.pagination import Page, PageParams

from app.api.deps import get_session
from app.core.security import AuthenticatedUser, get_current_user
from app.logging_config import get_logger
from app.models.activity import Activity
from app.models.base import utcnow
from app.models.favourite_activity import FavouriteActivity
from app.models.user_activity import UserActivity
from app.schemas.favourite import FavouriteExport
from app.schemas.submission import (
    ActivitiesExport,
    LoggedActivityOut,
    MyDayForActivity,
    SubmissionExport,
    UserActivityCreate,
    UserActivityOut,
    UserStats,
)
from app.utils.rate_limit import get_submission_rate_limiter
from app.utils.s3 import validate_proof_url
from app.services.award_outbox import deliver_award_now, enqueue_award
from app.services.impact import compute_impact
from app.services.limits import (
    check_limits,
    find_replay,
    fingerprint,
    lock_live_user,
)
from app.services.scoring import score_submission

router = APIRouter(tags=["submissions"])
log = get_logger(__name__)


def _parse_user_uuid(current_user: AuthenticatedUser) -> UUID:
    try:
        return UUID(current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid user id") from exc


def _validate_schema_fragment(schema: dict[str, Any], value: Any, path: str = "") -> None:
    # Activities saved before metadata_schema was validated (app/services/metadata_schema.py)
    # may hold anything: whatever this can't apply is skipped, never a 500.
    if not isinstance(schema, dict):
        return
    schema_type = schema.get("type")
    if not isinstance(schema_type, str):
        schema_type = None
    if schema_type:
        checker = {
            "string": lambda v: isinstance(v, str),
            # bool is a subclass of int in Python; reject True/False for numeric fields.
            "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
            "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
            "object": lambda v: isinstance(v, dict),
            "boolean": lambda v: isinstance(v, bool),
        }.get(schema_type)
        if checker and not checker(value):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Metadata field '{path or '<root>'}' must be of type {schema_type}",
            )
    if schema_type in {"number", "integer"}:
        minimum = schema.get("minimum") if _is_number(schema.get("minimum")) else None
        maximum = schema.get("maximum") if _is_number(schema.get("maximum")) else None
        if minimum is not None and value < minimum:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Metadata field '{path}' must be >= {minimum}",
            )
        if maximum is not None and value > maximum:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Metadata field '{path}' must be <= {maximum}",
            )
    if schema_type == "string" and isinstance(schema.get("enum"), list):
        if value not in schema["enum"]:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Metadata field '{path}' must be one of {schema['enum']}",
            )
    if schema_type == "object":
        properties = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        required = schema.get("required") if isinstance(schema.get("required"), list) else []
        for key in required:
            if not isinstance(key, str):
                continue
            if key not in value:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Metadata field '{key}' is required",
                )
        for key, subschema in properties.items():
            if key in value:
                child_path = f"{path}.{key}" if path else key
                _validate_schema_fragment(subschema, value[key], child_path)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _validate_metadata(schema: dict[str, Any] | None, metadata: dict[str, Any] | None) -> dict[str, Any]:
    metadata = metadata or {}
    if isinstance(schema, dict) and schema:
        if schema.get("type") == "object" and not isinstance(metadata, dict):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Metadata must be an object",
            )
        _validate_schema_fragment(schema, metadata)
    return metadata


async def _my_day(session: AsyncSession, submission: UserActivity) -> MyDayForActivity:
    """The person's logs of this activity on the submission's UTC day (it included), from this
    service's own table: exact at once, unlike the leaderboard's counters, which receive the
    log a moment later. The gateway adds it to everyone else's ("you and N others")."""
    day = submission.created_at.astimezone(dt.UTC).date()
    start = dt.datetime.combine(day, dt.time(), dt.UTC)
    in_day = (
        UserActivity.user_id == submission.user_id,
        UserActivity.activity_id == submission.activity_id,
        UserActivity.created_at >= start,
        UserActivity.created_at < start + dt.timedelta(days=1),
    )
    row = (
        await session.execute(
            select(
                func.count().label("logs"),  # pylint: disable=not-callable
                *(
                    func.coalesce(func.sum(UserActivity.impact[metric].as_float()), 0).label(metric)
                    for metric in IMPACT_METRICS
                ),
            ).where(*in_day)
        )
    ).one()
    impact = {m: round(float(v), 3) for m, v in row._mapping.items() if m != "logs" and v}
    return MyDayForActivity(day=day, logs=int(row.logs), impact=impact)


async def _logged(session: AsyncSession, submission: UserActivity) -> LoggedActivityOut:
    out = UserActivityOut.model_validate(submission, from_attributes=True)
    return LoggedActivityOut(**out.model_dump(), today=await _my_day(session, submission))


@router.post("/log", response_model=LoggedActivityOut, status_code=status.HTTP_201_CREATED)
async def log_activity(
    payload: UserActivityCreate,
    request: Request,
    response: Response,
    background_tasks: BackgroundTasks,
    idempotency_key: str | None = Header(
        default=None,
        alias=IDEMPOTENCY_HEADER,
        description="Optional; a retry with the same key returns the first log instead of a new one.",
    ),
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> LoggedActivityOut:
    key = parse_idempotency_key(idempotency_key)
    client_host = request.client.host if request.client else "unknown"
    await get_submission_rate_limiter().hit(f"{current_user.id}:{client_host}")

    user_uuid = _parse_user_uuid(current_user)

    activity = await session.get(Activity, payload.activity_id)
    if not activity or not activity.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity not found")

    if payload.proof_url:
        validate_proof_url(str(payload.proof_url))

    attributes = _validate_metadata(activity.metadata_schema, payload.attributes)

    # Under a per-user lock until commit: limits and the key can't be raced by a parallel request,
    # and a log arriving after the account's deletion is refused (tombstone).
    await lock_live_user(session, user_uuid)
    if key is not None:
        # done_seconds_ago is left out: it grows between retries of the same log. The first
        # attempt's done_at is kept.
        request_fp = fingerprint(
            {
                "activity_id": payload.activity_id,
                "attributes": attributes,
                "notes": payload.notes,
                "proof_url": str(payload.proof_url) if payload.proof_url else None,
            }
        )
        replay = await find_replay(session, user_uuid, key, request_fp)
        if replay is not None:
            # Already counted (and already in the outbox): return the first result unchanged.
            response.headers[REPLAYED_HEADER] = "true"
            return await _logged(session, replay)
    await check_limits(session, activity, user_uuid)

    earned_points = score_submission(
        default_points=activity.points,
        scoring_rule=activity.scoring_rule,
        metadata=attributes,
    )

    # One instant for both, so done_seconds_ago=0 is exactly created_at (the event's occurred_at).
    accepted_at = utcnow()
    done_at = None
    if payload.done_seconds_ago is not None:
        done_at = accepted_at - dt.timedelta(seconds=payload.done_seconds_ago)

    submission = UserActivity(
        user_id=user_uuid,
        activity_id=payload.activity_id,
        proof_url=str(payload.proof_url) if payload.proof_url else None,
        notes=payload.notes,
        attributes=attributes,
        earned_points=earned_points,
        impact=compute_impact(activity.impact, attributes) or None,
        idempotency_key=key,
        created_at=accepted_at,
        done_at=done_at,
    )
    session.add(submission)
    await session.flush()
    await session.refresh(submission)
    log.debug(
        "Activity logged",
        extra={
            "submission_id": str(submission.id),
            "activity_id": str(payload.activity_id),
            "user_id": str(user_uuid),
            "client_host": client_host,
            "earned_points": submission.earned_points,
            "attributes": attributes,
        },
    )

    # Saved with the submission (same transaction), so it can't be lost; sent right after the
    # response, and retried by the outbox worker until the leaderboard has it. Every log is
    # sent, 0 points included: it still counts in the shared "together" numbers.
    enqueue_award(session, submission)
    background_tasks.add_task(deliver_award_now, submission.id)

    # Still under the per-user lock: no other log of theirs can slip in between.
    return await _logged(session, submission)


@router.get("/my", response_model=Page[UserActivityOut])
async def list_my_submissions(
    page: PageParams = Depends(),
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Page[UserActivityOut]:
    user_uuid = _parse_user_uuid(current_user)
    mine = UserActivity.user_id == user_uuid

    total = await session.scalar(select(func.count()).select_from(UserActivity).where(mine))  # pylint: disable=not-callable
    result = await session.execute(
        select(UserActivity)
        .where(mine)
        .order_by(UserActivity.created_at.desc(), UserActivity.id)
        .limit(page.limit)
        .offset(page.offset)
    )
    submissions: Sequence[UserActivity] = result.scalars().all()
    log.debug("User submissions fetched", extra={"user_id": str(user_uuid), "count": len(submissions)})
    return Page.of([UserActivityOut.model_validate(s, from_attributes=True) for s in submissions], total or 0, page)


async def _stats(session: AsyncSession, user_uuid: UUID) -> UserStats:
    total_points = await session.scalar(
        select(func.coalesce(func.sum(UserActivity.earned_points), 0)).where(
            UserActivity.user_id == user_uuid
        )
    )
    total_logs = await session.scalar(
        select(func.count()).select_from(UserActivity).where(UserActivity.user_id == user_uuid)  # pylint: disable=not-callable
    )

    impact_sums = (
        await session.execute(
            select(
                *(
                    func.coalesce(func.sum(UserActivity.impact[metric].as_float()), 0).label(metric)
                    for metric in IMPACT_METRICS
                )
            ).where(UserActivity.user_id == user_uuid)
        )
    ).one()

    return UserStats(
        total_points=int(total_points or 0),
        total_logs=int(total_logs or 0),
        impact={m: round(float(v), 3) for m, v in impact_sums._mapping.items() if v},
    )


@router.get("/my/stats", response_model=UserStats)
async def get_my_stats(
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> UserStats:
    return await _stats(session, _parse_user_uuid(current_user))


@router.get("/my/export", response_model=ActivitiesExport)
async def export_my_submissions(
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ActivitiesExport:
    """Every log of the caller's, oldest first, with all its fields, their totals and their
    favourites (GDPR export).

    Not paginated on purpose: an export is one complete document.
    """
    user_uuid = _parse_user_uuid(current_user)
    rows = (
        await session.execute(
            select(UserActivity, Activity.title)
            .join(Activity, Activity.id == UserActivity.activity_id, isouter=True)
            .where(UserActivity.user_id == user_uuid)
            .order_by(UserActivity.created_at, UserActivity.id)
        )
    ).all()
    submissions = [
        SubmissionExport.model_validate(
            {
                **UserActivityOut.model_validate(submission, from_attributes=True).model_dump(),
                "activity_title": title,
                "idempotency_key": submission.idempotency_key,
            }
        )
        for submission, title in rows
    ]
    favourites = [
        FavouriteExport(activity_id=f.activity_id, activity_title=title, position=f.position, created_at=f.created_at)
        for f, title in (
            await session.execute(
                select(FavouriteActivity, Activity.title)
                .join(Activity, Activity.id == FavouriteActivity.activity_id)
                .where(FavouriteActivity.user_id == user_uuid)
                .order_by(FavouriteActivity.position)
            )
        ).all()
    ]
    log.info(
        "Submissions exported",
        extra={"user_id": str(user_uuid), "count": len(submissions), "favourites": len(favourites)},
    )
    return ActivitiesExport(submissions=submissions, stats=await _stats(session, user_uuid), favourites=favourites)
