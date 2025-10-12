from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from app.services.auth import AuthClient

router = APIRouter(prefix="/auth", tags=["auth"])

auth_client = AuthClient()


@router.post("/login")
async def login(payload: dict[str, str]):
    return await auth_client.login(payload)


@router.post("/register", status_code=201)
async def register(payload: dict[str, str]):
    return await auth_client.register(payload)


@router.post("/refresh")
async def refresh(payload: dict[str, str]):
    refresh_token = payload.get("refresh_token")
    if not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="refresh_token missing",
        )
    return await auth_client.refresh(refresh_token)
