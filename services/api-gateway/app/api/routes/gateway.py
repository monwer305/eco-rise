from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, status

from app.services.activity import ActivityClient
from app.services.auth import AuthClient
from app.services.leaderboard import LeaderboardClient

router = APIRouter(tags=["gateway"])

auth_client = AuthClient()
activity_client = ActivityClient()
leaderboard_client = LeaderboardClient()


def _require_token(authorization: str | None = Header(default=None)) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authorization header missing")
    return authorization.split(" ", 1)[1]


@router.get("/me/summary")
async def get_summary(token: str = Depends(_require_token)):
    profile = await auth_client.verify(token)
    stats = await activity_client.my_stats(token)
    leaderboard = await leaderboard_client.me(token)
    return {
        "profile": profile,
        "activity_stats": stats,
        "leaderboard": leaderboard,
    }
