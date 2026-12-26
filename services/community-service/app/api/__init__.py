from fastapi import APIRouter

from app.api.routes import admin, community, health, internal, leaderboard
from app.milestones.routes import router as milestones_router
from app.story.routes import router as story_router

router = APIRouter()
router.include_router(health.router)
router.include_router(leaderboard.router, prefix="/leaderboard")
router.include_router(community.router, prefix="/community")
router.include_router(milestones_router, prefix="/community")
router.include_router(story_router, prefix="/community")
router.include_router(internal.router, prefix="/internal")
router.include_router(admin.router, prefix="/admin")
