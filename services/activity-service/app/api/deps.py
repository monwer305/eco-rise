"""Reusable dependency functions for API routes."""

from __future__ import annotations

from collections.abc import AsyncGenerator

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.config_utils import ConfigMapper
from app.core.security import AuthenticatedUser, get_current_user
from app.db import get_db


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    settings = ConfigMapper.get()
    async with get_db(settings.DATABASE_URL) as session:
        yield session


async def get_authenticated_user(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
    return user
