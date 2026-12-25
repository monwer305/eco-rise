"""Circles bodies (mirror community-service's ``app/circles/schemas.py``, ADR 0013).

People appear only by member reference, random per membership. Never a user id: that would link a
member to a leaderboard or to another circle.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from eco_common.nouns import ActivityNoun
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


ReportReason = Literal["harassment", "hate", "sexual_content", "spam", "other"]


class CircleReportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: ReportReason
    member_id: UUID | None = Field(default=None, description="The member it's about; without one, the circle")


class CircleLeave(BaseModel):
    """Only an owner with other members has to send one."""

    model_config = ConfigDict(extra="forbid")

    successor_id: UUID | None = Field(default=None, description="The member reference of who takes over")
    report: CircleReportCreate | None = Field(
        default=None,
        description="Also report the circle or a member to the operators; if that is refused, the caller hasn't left",
    )


class CirclePairTotals(BaseModel):
    model_config = ConfigDict(extra="forbid")

    show: bool = Field(description="True to agree, false to withdraw")
    other_member_id: UUID = Field(
        default=None,
        json_schema_extra=lambda schema: schema.pop("default"),  # may be left out, but not null
        description="The other person's member reference, as the app showed them when the caller agreed. Apps "
        "should always send it: without it, the caller agrees with whoever is the other member by now. Ignored "
        "when withdrawing",
    )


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


class CircleWeek(BaseModel):
    """One of the circle's weeks. Logs of everyone together, never whose they were."""

    starts_on: date = Field(description="A Monday, in the circle's time zone")
    ends_on: date
    counted_from: date | None = Field(
        description="Set when the caller joined during this week: the day after, the first they see logs from"
    )
    logs: int


class CircleNumbers(BaseModel):
    """What the circle did together, as far as the caller may see it. Moves once a day, 5 minutes
    after the circle's midnight."""

    state: Literal["too_few_members", "pair_not_agreed", "starting", "shown"] = Field(
        description="`pair_not_agreed`: two members who haven't both agreed; `starting`: shown on `first_shown_on`"
    )
    first_shown_on: date | None = Field(description="Only while `starting`")
    updated_on: date | None = Field(description="Only when `shown`: the circle's today; logs count up to the day before")
    this_week: CircleWeek | None = Field(description="Null unless `shown`")
    last_week: CircleWeek | None = Field(
        description="Null unless `shown`, and when it was over by the day after the caller joined"
    )


class CircleChallengeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    activity_id: UUID
    target: int = Field(ge=1, le=100_000, description="Logs, of everyone together")
    days: int = Field(ge=3, le=31, description="Whole days, from the circle's next midnight")


class NewCircleChallenge(BaseModel):
    """A goal the circle works on together: so many logs of one activity. Nothing says who set it."""

    id: UUID
    activity_id: UUID
    activity_title: str = Field(description="As it was when the challenge was created")
    # Optional in the spec (added after /v1 was published), always sent by current services.
    activity_noun: ActivityNoun | None = Field(
        default=None,
        description='What its logs are called when counted ("38 of 100 bike rides"), as it was when the challenge '
        'was created; null: none, say "times"',
    )
    target: int = Field(description="Logs, of everyone together")
    starts_on: date = Field(description="In the circle's time zone, like `ends_on`")
    ends_on: date = Field(description="The last day")


class CircleChallenge(NewCircleChallenge):
    """A challenge as the caller may see it. Its numbers move once a day, with the circle's others."""

    state: Literal["upcoming", "running", "closing", "finished"] = Field(
        description="`closing`: over, but late logs still count, for about three days"
    )
    counted_from: date | None = Field(
        description="Set when the caller joined during it: the day after, the first they see logs from"
    )
    logs: int | None = Field(
        description="Null unless `numbers.state` is `shown`, and when the caller joined on its last day or later"
    )
    impact: dict[str, float] | None = Field(
        description="Per metric (`co2_kg`, `water_l`, `waste_kg`, `trees`), without zeros; null when `logs` is"
    )
    reached: bool | None = Field(
        description="Null when `logs` is. With `counted_from`, null until `finished`, then about everyone's logs, "
        "also those from before the caller joined"
    )


class CircleDetail(Circle):
    """One circle, with its numbers."""

    numbers: CircleNumbers
    challenge: CircleChallenge | None = Field(
        description="The one that isn't over, else the last one; never a cancelled one"
    )
    previous_challenge: CircleChallenge | None = Field(description="The one before it")


class CirclePage(Page[Circle]):
    """The caller's circles, in the order they joined."""

    # Optional in the spec (added after /v1 was published), always sent by current services.
    consent_version: int | None = Field(
        default=None, description="The version to agree to when starting a circle; also there without any circles"
    )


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


class ReportableCircle(BaseModel):
    """A circle whose owner removed the caller, who can still report it."""

    circle_id: UUID
    name: str = Field(description="The circle's name when they were removed")
    report_until: datetime = Field(description="30 days after they were removed")


class ReportableCirclePage(Page[ReportableCircle]):
    """The latest removal first."""


class Block(BaseModel):
    """Someone the caller blocked."""

    id: UUID
    name_then: str | None = Field(description="Their name as the caller saw it then")
    created_at: datetime


class BlockPage(Page[Block]):
    """Who the caller blocked, newest first."""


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
