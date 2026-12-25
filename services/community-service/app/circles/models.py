"""Tables of the circles module (ADR 0013). No other module reads or writes them."""

from __future__ import annotations

import uuid
from enum import StrEnum

from sqlalchemy import (
    Boolean, CheckConstraint, Column, Date, DateTime, ForeignKeyConstraint, Index, Integer, Numeric, String, UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.models import Base, utcnow

NAME_LENGTH = 40


class CircleRole(StrEnum):
    """A person's role in one circle; nothing to do with eco_common's account roles."""

    OWNER = "owner"
    MEMBER = "member"


class Circle(Base):
    __tablename__ = "circles"
    __table_args__ = (
        UniqueConstraint("invite_hash", name="uq_circles_invite_hash"),
        CheckConstraint("btrim(name) <> ''", name="ck_circles_name_not_blank"),
        CheckConstraint("(invite_hash IS NULL) = (invite_expires_at IS NULL)", name="ck_circles_invite_complete"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(NAME_LENGTH), nullable=False)
    time_zone = Column(String(64), nullable=False)  # IANA name, fixed at creation
    counting_since = Column(DateTime(timezone=True), nullable=True)  # null = numbers hidden
    invite_hash = Column(String(64), nullable=True)  # SHA-256 hex; the code itself is never stored
    invite_expires_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class CircleMember(Base):
    """``id`` is the public member reference; ``user_id`` never appears in a circle response."""

    __tablename__ = "circle_members"
    __table_args__ = (
        ForeignKeyConstraint(["circle_id"], ["circles.id"], name="fk_circle_members_circle_id", ondelete="CASCADE"),
        UniqueConstraint("circle_id", "user_id", name="uq_circle_members_circle_id_user_id"),
        CheckConstraint("role IN ('owner', 'member')", name="ck_circle_members_role"),
        Index("ix_circle_members_user_id", "user_id"),
        Index("uq_circle_members_one_owner", "circle_id", unique=True, postgresql_where=text("role = 'owner'")),
        Index(
            "uq_circle_members_user_id_idempotency_key", "user_id", "idempotency_key", unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    circle_id = Column(UUID(as_uuid=True), nullable=False)
    user_id = Column(UUID(as_uuid=True), nullable=False)
    role = Column(String(16), nullable=False)
    joined_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    consent_version = Column(Integer, nullable=False)
    consented_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    show_pair_totals = Column(Boolean, nullable=False, default=False)
    idempotency_key = Column(String(255), nullable=True)  # the request that started the circle, for its creator


class CircleWeekTotal(Base):
    """Logs added to one of the circle's weeks on one day. ``added_on`` is never returned."""

    __tablename__ = "circle_week_totals"
    __table_args__ = (
        ForeignKeyConstraint(["circle_id"], ["circles.id"], name="fk_circle_week_totals_circle_id", ondelete="CASCADE"),
        CheckConstraint("logs >= 0", name="ck_circle_week_totals_logs"),
    )

    circle_id = Column(UUID(as_uuid=True), primary_key=True)
    week_start = Column(Date, primary_key=True)  # a Monday, in the circle's time zone
    added_on = Column(Date, primary_key=True)  # the circle's day when it was counted
    logs = Column(Integer, nullable=False)


class CircleChallenge(Base):
    """So many logs of one activity between two of the circle's midnights. Not who set it.
    A cancelled one is deleted."""

    __tablename__ = "circle_challenges"
    __table_args__ = (
        ForeignKeyConstraint(["circle_id"], ["circles.id"], name="fk_circle_challenges_circle_id", ondelete="CASCADE"),
        CheckConstraint("target BETWEEN 1 AND 100000", name="ck_circle_challenges_target"),
        CheckConstraint("ends_at > starts_at", name="ck_circle_challenges_dates"),
        Index("ix_circle_challenges_circle_id_starts_at", "circle_id", "starts_at"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    circle_id = Column(UUID(as_uuid=True), nullable=False)
    activity_id = Column(UUID(as_uuid=True), nullable=False)
    activity_title = Column(String(255), nullable=False)  # as it was then; activity-service's limit
    activity_noun = Column(JSONB(none_as_null=True), nullable=True)  # {"one", "many"}, as it was then
    target = Column(Integer, nullable=False)  # logs
    starts_at = Column(DateTime(timezone=True), nullable=False)
    ends_at = Column(DateTime(timezone=True), nullable=False)  # the midnight after its last day
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class CircleChallengeTotal(Base):
    """What was added to a challenge on one day. ``added_on`` is never returned."""

    __tablename__ = "circle_challenge_totals"
    __table_args__ = (
        ForeignKeyConstraint(
            ["challenge_id"], ["circle_challenges.id"], name="fk_circle_challenge_totals_challenge_id", ondelete="CASCADE"
        ),
        CheckConstraint(
            "logs >= 0 AND co2_kg >= 0 AND water_l >= 0 AND waste_kg >= 0 AND trees >= 0",
            name="ck_circle_challenge_totals_non_negative",
        ),
    )

    challenge_id = Column(UUID(as_uuid=True), primary_key=True)
    added_on = Column(Date, primary_key=True)  # the circle's day when it was counted
    logs = Column(Integer, nullable=False)
    # One column per eco_common ImpactMetric
    co2_kg = Column(Numeric(16, 3), nullable=False, default=0)
    water_l = Column(Numeric(16, 3), nullable=False, default=0)
    waste_kg = Column(Numeric(16, 3), nullable=False, default=0)
    trees = Column(Numeric(16, 3), nullable=False, default=0)


class CircleRemoval(Base):
    """Someone the owner removed: they can't join again until the owner lifts it. A lifted one stays,
    unseen by the owner: for a while the person can still report the circle because of it."""

    __tablename__ = "circle_removals"
    __table_args__ = (
        ForeignKeyConstraint(["circle_id"], ["circles.id"], name="fk_circle_removals_circle_id", ondelete="CASCADE"),
        UniqueConstraint("circle_id", "user_id", name="uq_circle_removals_circle_id_user_id"),
        CheckConstraint("lifted_at IS NULL OR name_then IS NULL", name="ck_circle_removals_lifted_unnamed"),
        Index("ix_circle_removals_user_id", "user_id"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    circle_id = Column(UUID(as_uuid=True), nullable=False)
    circle_name = Column(String(NAME_LENGTH), nullable=False)  # as it was then
    user_id = Column(UUID(as_uuid=True), nullable=False)
    name_then = Column(String(255), nullable=True)  # as the owner saw it; cleared for a new owner
    removed_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    lifted_at = Column(DateTime(timezone=True), nullable=True)


class UserBlock(Base):
    """One person blocked another: neither sees the other's name in a circle any more."""

    __tablename__ = "user_blocks"
    __table_args__ = (
        UniqueConstraint(
            "blocker_user_id", "blocked_user_id", name="uq_user_blocks_blocker_user_id_blocked_user_id"
        ),
        CheckConstraint("blocker_user_id <> blocked_user_id", name="ck_user_blocks_two_people"),
        Index("ix_user_blocks_blocked_user_id", "blocked_user_id"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    blocker_user_id = Column(UUID(as_uuid=True), nullable=False)
    blocked_user_id = Column(UUID(as_uuid=True), nullable=False)
    name_then = Column(String(255), nullable=True)  # as the blocker saw it
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class ReportReason(StrEnum):
    HARASSMENT = "harassment"
    HATE = "hate"
    SEXUAL_CONTENT = "sexual_content"
    SPAM = "spam"
    OTHER = "other"


class CircleReport(Base):
    """A report to the operators. Outlives the circle; both person ids are cleared once handled."""

    __tablename__ = "circle_reports"
    __table_args__ = (
        CheckConstraint(
            "reason IN ('harassment', 'hate', 'sexual_content', 'spam', 'other')", name="ck_circle_reports_reason"
        ),
        CheckConstraint(
            "handled_at IS NULL OR (reporter_user_id IS NULL AND reported_user_id IS NULL)",
            name="ck_circle_reports_handled_unlinked",
        ),
        Index(
            "uq_circle_reports_one_open", "reporter_user_id", "target_ref", unique=True,
            postgresql_where=text("handled_at IS NULL AND reporter_user_id IS NOT NULL"),
        ),
        Index("ix_circle_reports_reported_user_id", "reported_user_id"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    circle_id = Column(UUID(as_uuid=True), nullable=False)
    circle_name = Column(String(NAME_LENGTH), nullable=False)
    target_ref = Column(UUID(as_uuid=True), nullable=False)  # a membership's id, or the circle's
    reporter_user_id = Column(UUID(as_uuid=True), nullable=True)
    reported_user_id = Column(UUID(as_uuid=True), nullable=True)
    reason = Column(String(32), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    handled_at = Column(DateTime(timezone=True), nullable=True)
