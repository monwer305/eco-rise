"""Circles bodies (mirror community-service's ``app/circles/schemas.py``, ADR 0013).

People appear only by member reference, random per membership. Never a user id: that would link a
member to a leaderboard or to another circle.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from eco_common.pagination import Page

Role = Literal["owner", "member"]
_NAME = "Trimmed; something visible, no control or format characters except emoji joiners"
_CONSENT = "The version of the consent text the person agreed to"


class CircleRename(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=40, description=_NAME)


class CircleCreate(CircleRename):
    """A new circle; the caller becomes its owner."""

    time_zone: str = Field(max_length=64, description="IANA name, like `Europe/Berlin`; never changes")
    consent_version: int = Field(description=_CONSENT)


class CircleLeave(BaseModel):
    """Only an owner with other members needs it."""

    model_config = ConfigDict(extra="forbid")

    successor_id: UUID | None = Field(default=None, description="The member reference of who takes over")


class CirclePairTotals(BaseModel):
    model_config = ConfigDict(extra="forbid")

    show: bool = Field(description="True to agree, false to withdraw")


class Circle(BaseModel):
    """A circle as one of its members sees it."""

    id: UUID
    name: str
    time_zone: str
    created_at: datetime
    member_count: int
    my_role: Role
    my_member_id: UUID = Field(description="The caller's member reference in this circle, new for every membership")
    show_pair_totals: bool = Field(
        description="The caller's own agreement to show a pair's numbers; ends when anyone joins or leaves"
    )
    invite_expires_at: datetime | None = Field(
        description="When the invite ends; null without a live one, and always for non-owners"
    )


class CirclePage(Page[Circle]):
    """The caller's circles, in the order they joined."""


class CircleMember(BaseModel):
    """A member as the others see them."""

    id: UUID = Field(description="The member reference, new for every membership")
    name: str | None = Field(description='Null when it can\'t be shown: say "A member"')
    role: Role
    is_me: bool


class CircleMemberPage(Page[CircleMember]):
    """Who is in the circle, longest-standing first."""


class CircleInvite(BaseModel):
    """A new invite. The code is shown this once (only its hash is kept): send it in a body or a
    link's fragment, never in a path or query."""

    code: str = Field(description="16 characters, usable as a link or typed")
    expires_at: datetime


class InviteCode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(max_length=64, description="Any case, with or without spaces and hyphens")


class CircleJoin(InviteCode):
    consent_version: int = Field(description=_CONSENT)


class InvitePreview(BaseModel):
    """What someone sees before they agree to join."""

    name: str
    member_count: int
    owner_name: str | None = Field(description="Null if the owner has no name now")
    consent_version: int = Field(description="The version to agree to when joining")
    already_member: bool


class CircleRemoval(BaseModel):
    """Someone the owner removed: they can't join again until it is lifted."""

    id: UUID
    name_then: str | None = Field(description="Their name as the owner saw it then; null after a change of owner")
    removed_at: datetime


class CircleRemovalPage(Page[CircleRemoval]):
    """Who was removed, newest first."""


class Block(BaseModel):
    """Someone the caller blocked."""

    id: UUID
    name_then: str | None = Field(description="Their name as the caller saw it then")
    created_at: datetime


class BlockPage(Page[Block]):
    """Who the caller blocked, newest first."""


ReportReason = Literal["harassment", "hate", "sexual_content", "spam", "other"]


class CircleReportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: ReportReason
    member_id: UUID | None = Field(default=None, description="The member it's about; without one, the circle")


class CircleReport(BaseModel):
    """For operators only: the one circles answer with user ids."""

    id: UUID
    circle_id: UUID
    circle_name: str
    target_ref: UUID = Field(description="The membership it's about, or the circle's own id")
    reason: ReportReason
    reporter_user_id: UUID | None = Field(description="Null once handled, or if they deleted their account")
    reported_user_id: UUID | None = Field(description="The same; always null for a report about the circle")
    created_at: datetime
    handled_at: datetime | None


class CircleReportPage(Page[CircleReport]):
    """Open reports first, the oldest first."""
