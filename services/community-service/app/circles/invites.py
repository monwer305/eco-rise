"""Invite codes: making, revoking, previewing and joining with one (ADR 0013).

A code is shown once and only its hash is stored. It never goes in a path, a query, a log or an
error. Every reason a code doesn't work is the same ``NoSuchInvite``.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import secrets
import uuid

from sqlalchemy import Row, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.circles.membership import lock_circle, member_count_changed
from app.circles.models import Circle, CircleMember, CircleRole
from app.circles.service import CONSENT_VERSION, MAX_CIRCLES, TooManyCircles
from app.models import utcnow

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base32: no I, L, O, U
CODE_LENGTH = 16  # 80 bits
LIFETIME = dt.timedelta(days=7)
MAX_MEMBERS = 50
_READ_AS = str.maketrans("OIL", "011")


class NoSuchInvite(Exception):
    """The code is wrong, malformed, expired, revoked or replaced: callers can't tell which."""


class CircleFull(Exception):
    """The circle has MAX_MEMBERS members."""


def code_hash(typed: str) -> str:
    """The hash of a code as people type it: any case, spaces, hyphens, O for 0, I or L for 1.
    Input that can't be a code is hashed all the same, so it fails exactly like a wrong one."""
    code = "".join(typed.split()).replace("-", "").upper().translate(_READ_AS)
    return hashlib.sha256(code.encode(errors="surrogatepass")).hexdigest()


async def replace_invite(session: AsyncSession, circle_id: uuid.UUID) -> tuple[str, dt.datetime]:
    """A new code and when it ends; the old one stops working. The caller holds the circle's lock."""
    code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
    expires_at = utcnow() + LIFETIME
    await session.execute(
        update(Circle).where(Circle.id == circle_id).values(invite_hash=code_hash(code), invite_expires_at=expires_at)
    )
    return code, expires_at


async def preview(session: AsyncSession, hashed: str, user_id: uuid.UUID) -> Row:
    """What someone sees before they join: name, member_count, owner_id, already_member."""
    owner_id = (
        select(CircleMember.user_id)
        .where(CircleMember.circle_id == Circle.id, CircleMember.role == CircleRole.OWNER.value)
        .correlate(Circle)
        .scalar_subquery()
    )
    found = await session.execute(
        select(
            Circle.name,
            owner_id.label("owner_id"),
            func.count().label("member_count"),  # pylint: disable=not-callable
            func.bool_or(CircleMember.user_id == user_id).label("already_member"),
        )
        .join(CircleMember, CircleMember.circle_id == Circle.id)
        .where(Circle.invite_hash == hashed, Circle.invite_expires_at > utcnow())
        .group_by(Circle.id)
    )
    row = found.one_or_none()
    if row is None:
        raise NoSuchInvite
    return row


async def join(session: AsyncSession, hashed: str, user_id: uuid.UUID) -> tuple[uuid.UUID, bool]:
    """(circle, whether they joined now: False if they were in it already, and nothing changes).
    The caller holds the person's lock and has checked their name and consent."""
    # The expiry here too: a code that ran out then costs the same as a wrong one, and takes no lock.
    found = select(Circle.id).where(Circle.invite_hash == hashed, Circle.invite_expires_at > utcnow())
    circle_id = await session.scalar(found)
    if circle_id is None or not await lock_circle(session, circle_id):
        raise NoSuchInvite
    # Again, under the lock: the invite may have been replaced, revoked or run out while we waited.
    live = select(Circle.id).where(
        Circle.id == circle_id, Circle.invite_hash == hashed, Circle.invite_expires_at > utcnow()
    )
    # People who were removed or blocked will be refused here too, with the same exception.
    if await session.scalar(live) is None:
        raise NoSuchInvite

    members = (await session.scalars(select(CircleMember.user_id).where(CircleMember.circle_id == circle_id))).all()
    if user_id in members:
        return circle_id, False
    mine = select(func.count()).where(CircleMember.user_id == user_id)  # pylint: disable=not-callable
    if (await session.scalar(mine) or 0) >= MAX_CIRCLES:
        raise TooManyCircles
    if len(members) >= MAX_MEMBERS:
        raise CircleFull
    now = utcnow()
    session.add(
        CircleMember(
            circle_id=circle_id, user_id=user_id, role=CircleRole.MEMBER.value,
            joined_at=now, consent_version=CONSENT_VERSION, consented_at=now,
        )
    )
    await session.flush()
    await member_count_changed(session, circle_id)
    return circle_id, True
