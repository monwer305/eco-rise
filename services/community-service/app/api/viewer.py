"""Who is calling, for routes that read or write that person's own data."""

from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import GENERIC_AUTH_ERROR
from app.services.user_data import is_deleted, lock_user


def viewer_id(payload: dict) -> uuid.UUID:
    try:
        return uuid.UUID(str(payload.get("sub")))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_ERROR) from exc


async def living_viewer(session: AsyncSession, payload: dict) -> uuid.UUID:
    """The caller, locked for writing, unless their account was deleted (ADR 0007): their access
    token stays valid here until it expires, but a deleted person can't add anything. Generic
    401, like a bad token."""
    viewer = viewer_id(payload)
    await lock_user(session, viewer)  # a deletion running now finishes first, or waits for us
    if await is_deleted(session, viewer):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=GENERIC_AUTH_ERROR)
    return viewer
