"""Service-to-service endpoints (never exposed by the gateway). Require X-Internal-Secret."""

from __future__ import annotations

import hmac
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config_utils import ConfigMapper
from app.db import get_db_session
from app.enums import Visibility
from app.models import User

router = APIRouter(prefix="/internal", tags=["internal"])

MAX_PROFILE_IDS = 200


class PublicProfile(BaseModel):
    id: UUID
    display_name: str | None
    avatar_url: str | None = None  # public people only, like the name (ADR 0009)


class PublicProfiles(BaseModel):
    """Only the people who chose to be public. Anyone not listed must be shown anonymously."""

    items: list[PublicProfile]


def _require_internal_secret(request: Request) -> None:
    expected = ConfigMapper.get().INTERNAL_SECRET
    given = request.headers.get("X-Internal-Secret", "")
    if not expected or not hmac.compare_digest(given, expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")


@router.get(
    "/users/profiles",
    response_model=PublicProfiles,
    dependencies=[Depends(_require_internal_secret)],
)
def public_profiles(
    ids: list[UUID] = Query(..., max_length=MAX_PROFILE_IDS, description="User ids, repeated: ?ids=a&ids=b"),
    db: Session = Depends(get_db_session),
) -> PublicProfiles:
    """Display names and pictures of the given users who are public; anonymous, inactive or
    unknown people are left out."""
    rows = (
        db.query(User.id, User.display_name, User.avatar_url)
        .filter(
            User.id.in_(set(ids)),
            User.visibility == Visibility.PUBLIC.value,
            User.is_active.is_(True),
            User.disabled.is_(False),
        )
        .all()
    )
    return PublicProfiles(items=[PublicProfile(id=r.id, display_name=r.display_name, avatar_url=r.avatar_url) for r in rows])
