"""User submission endpoints."""

from __future__ import annotations

from typing import Any, Sequence
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session
from app.core.security import AuthenticatedUser, get_current_user
from app.config_utils import ConfigMapper
from app.logging_config import get_logger
from app.models.activity import Activity
from app.models.user_activity import UserActivity
from app.schemas.submission import UserActivityCreate, UserActivityOut, UserStats
from app.utils.rate_limit import get_submission_rate_limiter
from app.utils.s3 import validate_proof_url
from app.services.leaderboard_client import get_leaderboard_client
from app.services.message_bus import publish_activity_completed
from app.services.scoring import score_submission

router = APIRouter(tags=["submissions"])
log = get_logger(__name__)


def _parse_user_uuid(current_user: AuthenticatedUser) -> UUID:
    try:
        return UUID(current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid user id") from exc


def _validate_schema_fragment(schema: dict[str, Any], value: Any, path: str = "") -> None:
    schema_type = schema.get("type")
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
        minimum = schema.get("minimum")
        maximum = schema.get("maximum")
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
    if schema_type == "string" and "enum" in schema:
        if value not in schema["enum"]:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Metadata field '{path}' must be one of {schema['enum']}",
            )
    if schema_type == "object":
        properties = schema.get("properties", {})
        required = schema.get("required", [])
        for key in required:
            if key not in value:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Metadata field '{key}' is required",
                )
        for key, subschema in properties.items():
            if key in value:
                child_path = f"{path}.{key}" if path else key
                _validate_schema_fragment(subschema, value[key], child_path)


def _validate_metadata(schema: dict[str, Any] | None, metadata: dict[str, Any] | None) -> dict[str, Any]:
    metadata = metadata or {}
    if schema:
        if schema.get("type") == "object" and not isinstance(metadata, dict):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Metadata must be an object",
            )
        _validate_schema_fragment(schema, metadata)
    return metadata


@router.post("/log", response_model=UserActivityOut, status_code=status.HTTP_201_CREATED)
async def log_activity(
    payload: UserActivityCreate,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> UserActivityOut:
    client_host = request.client.host if request.client else "unknown"
    await get_submission_rate_limiter().hit(f"{current_user.id}:{client_host}")

    user_uuid = _parse_user_uuid(current_user)

    activity = await session.get(Activity, payload.activity_id)
    if not activity or not activity.is_active:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity not found")

    if payload.proof_url:
        validate_proof_url(str(payload.proof_url))

    attributes = _validate_metadata(activity.metadata_schema, payload.attributes)

    earned_points = score_submission(
        default_points=activity.points,
        scoring_rule=activity.scoring_rule,
        metadata=attributes,
    )

    submission = UserActivity(
        user_id=user_uuid,
        activity_id=payload.activity_id,
        proof_url=str(payload.proof_url) if payload.proof_url else None,
        notes=payload.notes,
        attributes=attributes,
        earned_points=earned_points,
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

    settings = ConfigMapper.get()
    points = submission.earned_points or 0
    occurred_at = submission.created_at.isoformat()
    if points <= 0:
        log.debug("No points to award", extra={"submission_id": str(submission.id)})
    elif settings.RABBITMQ_URL:
        background_tasks.add_task(
            publish_activity_completed,
            event_id=str(submission.id),
            user_id=str(user_uuid),
            activity_id=str(payload.activity_id),
            points=points,
            timestamp=occurred_at,
        )
    else:
        background_tasks.add_task(
            _award_points_async,
            str(submission.id),
            str(user_uuid),
            points,
            occurred_at,
        )

    return UserActivityOut.model_validate(submission, from_attributes=True)


@router.get("/my", response_model=list[UserActivityOut])
async def list_my_submissions(
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[UserActivityOut]:
    user_uuid = _parse_user_uuid(current_user)

    result = await session.execute(
        select(UserActivity)
        .where(UserActivity.user_id == user_uuid)
        .order_by(UserActivity.created_at.desc())
    )
    submissions: Sequence[UserActivity] = result.scalars().all()
    log.debug("User submissions fetched", extra={"user_id": str(user_uuid), "count": len(submissions)})
    return [UserActivityOut.model_validate(s, from_attributes=True) for s in submissions]


@router.get("/my/stats", response_model=UserStats)
async def get_my_stats(
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> UserStats:
    user_uuid = _parse_user_uuid(current_user)

    total_points = await session.scalar(
        select(func.coalesce(func.sum(UserActivity.earned_points), 0)).where(
            UserActivity.user_id == user_uuid
        )
    )
    total_logs = await session.scalar(
        select(func.count()).select_from(UserActivity).where(UserActivity.user_id == user_uuid)  # pylint: disable=not-callable
    )

    return UserStats(
        total_points=int(total_points or 0),
        total_logs=int(total_logs or 0),
    )


async def _award_points_async(
    submission_id: str, user_id: str, points: int, occurred_at: str
) -> None:
    leaderboard_client = get_leaderboard_client()
    try:
        await leaderboard_client.award_points(
            event_id=submission_id,
            user_id=user_id,
            points=points,
            occurred_at=occurred_at,
        )
        log.debug(
            "Leaderboard updated",
            extra={
                "submission_id": submission_id,
                "user_id": user_id,
                "points": points,
            },
        )
    except HTTPException:
        log.warning(
            "Failed to update leaderboard",
            extra={
                "submission_id": submission_id,
                "user_id": user_id,
            },
            exc_info=True,
        )
