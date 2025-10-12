from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, status

from app.services.activity import ActivityClient

router = APIRouter(prefix="/activities", tags=["activities"])

activity_client = ActivityClient()


@router.get("/")
async def list_activities() -> list[dict[str, Any]]:
    return await activity_client.list_public()


def _require_token(authorization: str | None = Header(default=None)) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authorization header missing")
    return authorization.split(" ", 1)[1]


@router.post("/log", status_code=201)
async def log_activity(payload: dict[str, Any], token: str = Depends(_require_token)):
    return await activity_client.log_activity(token, payload)
