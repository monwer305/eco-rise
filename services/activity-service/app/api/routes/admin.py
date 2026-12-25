"""Privileged endpoints for managing activities and submissions."""

from __future__ import annotations

from typing import Any, Sequence
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from eco_common.pagination import Page, PageParams

from app.api.deps import get_session
from app.core.security import AuthenticatedUser, get_current_user, require_role
from eco_common.enums import UserRole
from app.logging_config import get_logger
from app.models.activity import Activity
from app.models.user_activity import UserActivity
from app.schemas.activity import ActivityCreate, ActivityOut, ActivityUpdate
from app.services.impact import validate_impact
from app.services.metadata_schema import validate_metadata_schema
from app.services.scoring import validate_scoring_rule
from app.schemas.submission import UserActivityOut

log = get_logger(__name__)
router = APIRouter(
    tags=["activities"],
    dependencies=[Depends(require_role(UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN))],
)

def _parse_admin_uuid(current_user: AuthenticatedUser) -> UUID:
    try:
        return UUID(current_user.id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid admin id") from exc


def _validate_metadata_schema(schema: dict[str, Any] | None) -> None:
    validate_metadata_schema(schema)


@router.post("/", response_model=ActivityOut, status_code=status.HTTP_201_CREATED)
async def create_activity(
    activity: ActivityCreate,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ActivityOut:
    creator_id = _parse_admin_uuid(current_user)

    existing_stmt = select(Activity.id).where(
        func.lower(Activity.title) == activity.title.lower()
    )
    if (await session.execute(existing_stmt)).scalar() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Activity title already exists")

    _validate_metadata_schema(activity.metadata_schema)
    validate_scoring_rule(activity.scoring_rule)
    validate_impact(activity.impact)

    record = Activity(
        **activity.model_dump(mode="json"),
        created_by=creator_id,
        updated_by=creator_id,
    )
    session.add(record)
    await session.flush()
    await session.refresh(record)
    log.info(
        "Activity created",
        extra={"activity_id": str(record.id), "created_by": str(creator_id)},
    )
    return ActivityOut.model_validate(record, from_attributes=True)


@router.put("/{activity_id}", response_model=ActivityOut)
async def update_activity(
    activity_id: UUID,
    payload: ActivityUpdate,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ActivityOut:
    updater_id = _parse_admin_uuid(current_user)

    record = await session.get(Activity, activity_id)
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity not found")

    update_data = payload.model_dump(exclude_unset=True, mode="json")

    new_title = update_data.get("title")
    if new_title and new_title.lower() != record.title.lower():
        existing_stmt = select(Activity.id).where(func.lower(Activity.title) == new_title.lower())
        existing_stmt = existing_stmt.where(Activity.id != activity_id)
        if (await session.execute(existing_stmt)).scalar() is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Activity title already exists")

    if "metadata_schema" in update_data:
        _validate_metadata_schema(update_data["metadata_schema"])
    if "scoring_rule" in update_data:
        validate_scoring_rule(update_data["scoring_rule"])
    if "impact" in update_data:
        validate_impact(update_data["impact"])

    for field, value in update_data.items():
        setattr(record, field, value)

    record.updated_by = updater_id
    await session.flush()
    await session.refresh(record)
    log.info(
        "Activity updated",
        extra={"activity_id": str(record.id), "updated_by": str(updater_id)},
    )
    return ActivityOut.model_validate(record, from_attributes=True)


@router.patch("/{activity_id}/activate", response_model=ActivityOut)
async def toggle_activity(
    activity_id: UUID,
    *,
    is_active: bool,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ActivityOut:
    updater_id = _parse_admin_uuid(current_user)

    record = await session.get(Activity, activity_id)
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity not found")

    record.is_active = is_active
    record.updated_by = updater_id
    await session.flush()
    await session.refresh(record)
    log.info(
        "Activity activation toggled",
        extra={
            "activity_id": str(record.id),
            "is_active": record.is_active,
            "updated_by": str(updater_id),
        },
    )
    return ActivityOut.model_validate(record, from_attributes=True)


@router.delete("/{activity_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def delete_activity(
    activity_id: UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    admin_id = _parse_admin_uuid(current_user)

    record = await session.get(Activity, activity_id)
    if not record:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity not found")

    # Deleting would erase people's history (their submissions), while the points they earned
    # stay on the leaderboard. Once anyone has logged it, an activity can only be deactivated.
    logged = await session.scalar(
        select(UserActivity.id).where(UserActivity.activity_id == activity_id).limit(1)
    )
    if logged is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Activity has been logged by users; deactivate it instead",
        )

    await session.delete(record)
    await session.flush()
    log.info(
        "Activity deleted",
        extra={"activity_id": str(activity_id), "deleted_by": str(admin_id)},
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/submissions", response_model=Page[UserActivityOut])
async def list_submissions(
    # Everyone's logs and notes: no org_admin until organisations scope them (Phase 5).
    _: AuthenticatedUser = Depends(require_role(UserRole.SUPER_ADMIN)),
    page: PageParams = Depends(),
    user_id: UUID | None = None,
    activity_id: UUID | None = None,
    session: AsyncSession = Depends(get_session),
) -> Page[UserActivityOut]:
    filters = []
    if user_id:
        filters.append(UserActivity.user_id == user_id)
    if activity_id:
        filters.append(UserActivity.activity_id == activity_id)

    total_stmt = select(func.count()).select_from(UserActivity)  # pylint: disable=not-callable
    for condition in filters:
        total_stmt = total_stmt.where(condition)
    total = await session.scalar(total_stmt)

    query = select(UserActivity).order_by(UserActivity.created_at.desc(), UserActivity.id)
    for condition in filters:
        query = query.where(condition)
    query = query.limit(page.limit).offset(page.offset)

    result = await session.execute(query)
    submissions: Sequence[UserActivity] = result.scalars().all()
    return Page.of([UserActivityOut.model_validate(s, from_attributes=True) for s in submissions], total or 0, page)
