from fastapi import APIRouter

from app.api.v1 import auth, user, post, comment, interaction, feed, devtest

router = APIRouter(prefix="/v1")
router.include_router(auth.router)
router.include_router(user.router)
router.include_router(post.router)
router.include_router(comment.router)
router.include_router(interaction.router)
router.include_router(feed.router)
router.include_router(devtest.router)