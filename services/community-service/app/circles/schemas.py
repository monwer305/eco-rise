from __future__ import annotations

import unicodedata
import zoneinfo
from datetime import date, datetime
from enum import StrEnum
from functools import lru_cache
from typing import Annotated, Any
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictBool, StrictInt, StringConstraints, model_validator

from eco_common.nouns import ActivityNoun
from eco_common.pagination import Page

from app.circles.models import NAME_LENGTH, ReportReason

# Joiners inside emoji (a family) and in some scripts; every other format character is refused.
_JOINERS = "\u200c\u200d"
# Letters and symbols by category, but drawn as nothing: Hangul fillers and the blank braille cell.
_BLANKS = "\u115f\u1160\u3164\uffa0\u2800"


def _visible_name(value: str) -> str:
    categories = [(ch, unicodedata.category(ch)) for ch in value]
    # Cc control, Cf format (bidi overrides, zero-width space), Cs lone surrogates,
    # Cn unassigned and noncharacters, Zl/Zp line breaks.
    if any(cat in ("Cc", "Cf", "Cs", "Cn", "Zl", "Zp") and ch not in _JOINERS for ch, cat in categories):
        raise ValueError("can't contain control, format or unassigned characters")
    if not any(cat[0] in "LNPS" and ch not in _BLANKS for ch, cat in categories):
        raise ValueError("needs at least one visible character")
    return value


@lru_cache(maxsize=1)
def _time_zones() -> frozenset[str]:
    # Reads the zone files, so once. "localtime" is this machine's own zone, "Factory" a placeholder.
    return frozenset(zoneinfo.available_timezones() - {"localtime", "Factory"})


def _known_time_zone(value: str) -> str:
    if value not in _time_zones():
        raise ValueError("must be an IANA time zone, like Europe/Berlin")
    return value


CircleName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=NAME_LENGTH),
    AfterValidator(_visible_name),
]


class CircleRename(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: CircleName


class CircleCreate(CircleRename):
    time_zone: Annotated[str, StringConstraints(max_length=64), AfterValidator(_known_time_zone)] = Field(
        description="IANA name; never changes"
    )
    consent_version: StrictInt = Field(description="The version of the consent text the person agreed to")


class CircleOut(BaseModel):
    """A circle as one of its members sees it."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    time_zone: str
    created_at: datetime
    member_count: int
    my_role: str
    my_member_id: UUID = Field(description="The caller's member reference in this circle, new for every membership")
    show_pair_totals: bool = Field(description="The caller's own agreement to show a pair's numbers; ends when anyone joins or leaves")
    invite_expires_at: datetime | None = Field(description="When the invite ends; null without a live one, and always for non-owners")


class CirclePage(Page[CircleOut]):
    """The caller's circles, and what they need to start one."""

    consent_version: int = Field(description="The version to agree to when starting a circle")


class NumbersState(StrEnum):
    TOO_FEW_MEMBERS = "too_few_members"  # the caller is alone
    PAIR_NOT_AGREED = "pair_not_agreed"  # two, who haven't both agreed
    STARTING = "starting"  # the first whole day isn't over
    SHOWN = "shown"


class CircleWeek(BaseModel):
    starts_on: date = Field(description="A Monday, in the circle's time zone")
    ends_on: date
    counted_from: date | None = Field(
        description="Set when the caller joined during this week: the day after, the first they see logs from"
    )
    logs: int = Field(description="Logs of all members together that were added before today")


class CircleNumbers(BaseModel):
    """What the circle did together, as far as the caller may see it."""

    state: NumbersState
    first_shown_on: date | None = Field(default=None, description="While `starting`: when the numbers show")
    updated_on: date | None = Field(default=None, description="The circle's today: numbers move once a day, 5 minutes after its midnight")
    this_week: CircleWeek | None = Field(default=None, description="Null unless `shown`")
    last_week: CircleWeek | None = Field(
        default=None, description="Null unless `shown`, and when it was over by the day after the caller joined"
    )


class ChallengeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    activity_id: UUID
    target: StrictInt = Field(ge=1, le=100_000, description="Logs, of everyone together")
    days: StrictInt = Field(ge=3, le=31, description="Whole days, from the circle's next midnight")


class ChallengeOut(BaseModel):
    """A circle's shared challenge. Nothing says who set it."""

    id: UUID
    activity_id: UUID
    activity_title: str = Field(description="As it was when the challenge was created")
    activity_noun: ActivityNoun | None = Field(description="What its logs are called when counted, copied like the title")
    target: int
    starts_on: date = Field(description="In the circle's time zone, like `ends_on`")
    ends_on: date = Field(description="The last day")


class ChallengeState(StrEnum):
    UPCOMING = "upcoming"
    RUNNING = "running"
    CLOSING = "closing"  # over, but late logs still count
    FINISHED = "finished"  # its numbers don't move any more


class ChallengeSeen(ChallengeOut):
    """A challenge as one member sees it. Its numbers move once a day, with the circle's others."""

    state: ChallengeState
    counted_from: date | None = Field(
        default=None, description="Set when the caller joined during it: the day after, the first they see logs from"
    )
    logs: int | None = Field(
        default=None, description="Null unless `numbers.state` is `shown`, and when the caller joined on its last day or later"
    )
    impact: dict[str, float] | None = Field(default=None, description="By metric, without zeros; null when `logs` is")
    reached: bool | None = Field(
        default=None,
        description="Null when `logs` is. With `counted_from`, null until `finished`, then about everyone's logs, also earlier ones",
    )


class CircleDetail(CircleOut):
    numbers: CircleNumbers
    challenge: ChallengeSeen | None = Field(description="The one that isn't over, else the last one; never a cancelled one")
    previous_challenge: ChallengeSeen | None = Field(description="The one before it")


class MemberOut(BaseModel):
    """A member as the others see them: no user id, no join date, no consent."""

    id: UUID = Field(description="The member reference, new for every membership")
    name: str | None = Field(description="Null when they have none now or it couldn't be looked up")
    role: str
    is_me: bool


class RemovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name_then: str | None = Field(description="Their name as the owner saw it then; null after a change of owner")
    removed_at: datetime


class BlockOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name_then: str | None = Field(description="Their name as the caller saw it then")
    created_at: datetime


class ReportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: ReportReason
    member_id: UUID | None = Field(default=None, description="The member it's about; without one, the circle")


class ReportOut(BaseModel):
    """For operators only: the one circles answer that has user ids."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    circle_id: UUID
    circle_name: str
    target_ref: UUID = Field(description="The membership it's about, or the circle's own id")
    reason: str
    reporter_user_id: UUID | None = Field(description="Null once handled, or if they deleted their account")
    reported_user_id: UUID | None = Field(description="The same; always null for a report about the circle")
    created_at: datetime
    handled_at: datetime | None


class ReportableOut(BaseModel):
    """A circle the caller was removed from and can still report. Not whether they may join again."""

    circle_id: UUID
    name: str = Field(description="The circle's name when they were removed")
    report_until: datetime


class LeaveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    successor_id: UUID | None = Field(default=None, description="An owner with others: the member who takes over")
    report: ReportRequest | None = Field(
        default=None, description="Also report the circle or a member; if that is refused, the caller hasn't left"
    )


class PairTotalsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    show: StrictBool
    # Null is refused, so an app that lost track of who it is about doesn't agree with just anyone.
    other_member_id: UUID = Field(default=None, description="Whom they agree with; left out, whoever it is now")

    @model_validator(mode="before")
    @classmethod
    def _withdrawing_ignores_whom(cls, body: Any) -> Any:
        """Whatever it holds: nobody may be stopped from withdrawing."""
        if isinstance(body, dict) and body.get("show") is False:
            return {key: value for key, value in body.items() if key != "other_member_id"}
        return body


class InviteOut(BaseModel):
    code: str = Field(description="Shown this once: only its hash is kept")
    expires_at: datetime


class InvitePreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(max_length=64, description="Any case, with or without spaces and hyphens")


class JoinRequest(InvitePreviewRequest):
    consent_version: StrictInt = Field(description="The version of the consent text the person agreed to")


class InvitePreview(BaseModel):
    """What someone sees before they agree to join."""

    name: str
    member_count: int
    owner_name: str | None = Field(description="Null if the owner has no name now")
    consent_version: int = Field(description="The version to agree to when joining")
    already_member: bool


class CircleExport(BaseModel):
    """A circle the person is in, as kept about them: nothing about the other members."""

    name: str
    role: str
    joined_at: datetime
    consent_version: int
    consented_at: datetime
    show_pair_totals: bool
    idempotency_key: str | None  # sent by the person's app when it started the circle


class CircleRemovalExport(BaseModel):
    """The person was removed from a circle."""

    circle_name: str
    removed_at: datetime


class CircleBlockExport(BaseModel):
    """The person blocked someone. Only when: who it was is the other person's data."""

    created_at: datetime


class CircleReportExport(BaseModel):
    """An open report the person made. Not whom it was about: that is the other person's data."""

    circle_name: str
    reason: str
    created_at: datetime
