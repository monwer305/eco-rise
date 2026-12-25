"""Service-to-service endpoints (never exposed by the gateway). Require X-Internal-Secret."""

from __future__ import annotations

import hmac
from collections.abc import Callable, Coroutine
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from eco_common.names import is_visible_name

from app.config_utils import ConfigMapper
from app.db import get_db_session
from app.enums import Visibility
from app.models import User

MAX_PROFILE_IDS = 200
MAX_NAME_IDS = 200


class PublicProfile(BaseModel):
    id: UUID
    display_name: str | None
    avatar_url: str | None = None  # public people only, like the name (ADR 0009)


class PublicProfiles(BaseModel):
    """Only the people who chose to be public. Anyone not listed must be shown anonymously."""

    items: list[PublicProfile]


class NamesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ids: list[UUID] = Field(min_length=1, max_length=MAX_NAME_IDS)


class MemberName(BaseModel):
    id: UUID
    name: str


class MemberNames(BaseModel):
    """Anyone not listed has no name to show; why (unknown, inactive, unnamed) isn't told."""

    items: list[MemberName]


def _require_internal_secret(request: Request) -> None:
    expected = ConfigMapper.get().INTERNAL_SECRET
    given = request.headers.get("X-Internal-Secret", "")
    if not expected or not hmac.compare_digest(given.encode("latin-1"), expected.encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")


class _SecretFirstRoute(APIRoute):
    """Checks the secret before the body is read. FastAPI parses the body before it runs any
    dependency, so with `Depends` alone malformed JSON would be a 422 without the secret."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def secret_first(request: Request) -> Response:
            _require_internal_secret(request)
            return await handler(request)

        return secret_first


router = APIRouter(prefix="/internal", tags=["internal"], route_class=_SecretFirstRoute)


@router.get("/users/profiles", response_model=PublicProfiles)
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


@router.post("/users/names", response_model=MemberNames)
def member_names(payload: NamesRequest, db: Session = Depends(get_db_session)) -> MemberNames:
    """Display names of active people WHATEVER their visibility, only to show people who share a
    circle to each other (ADR 0013), without names that the rule for new
    ones refuses. Anything else, leaderboards included, uses /users/profiles."""
    rows = (
        db.query(User.id, User.display_name)
        .filter(User.id.in_(set(payload.ids)), User.is_active.is_(True), User.disabled.is_(False))
        .all()
    )
    return MemberNames(items=[MemberName(id=r.id, name=r.display_name) for r in rows if is_visible_name(r.display_name)])
