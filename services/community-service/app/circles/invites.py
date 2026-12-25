"""Invite codes: making, revoking and previewing one (ADR 0013).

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

from app.circles.models import Circle, CircleMember, CircleRole
from app.models import utcnow

ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base32: no I, L, O, U
CODE_LENGTH = 16  # 80 bits
LIFETIME = dt.timedelta(days=7)
_READ_AS = str.maketrans("OIL", "011")


class NoSuchInvite(Exception):
    """The code is wrong, malformed, expired, revoked or replaced: callers can't tell which."""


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
