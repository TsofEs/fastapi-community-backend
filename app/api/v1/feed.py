from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.api.dependencies import get_current_user
from app.models.user import User
from app.repositories.feed_repo import FeedRepository
from app.repositories.post_repo import PostRepository
from app.services.feed_service import FeedService
from app.services.post_service import PostService
from app.schemas.post_schema import PostSummary

router = APIRouter(
    prefix="/feed",
    tags=["feed"]
)

feed_service = FeedService(feed_repo=FeedRepository())
post_service = PostService(post_repo=PostRepository())

# 获取用户关注文章动态
@router.get("/")
async def get_user_feed(
    page: int = 1,
    size: int = 20,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    try:
        posts, total = await feed_service.get_user_feed(db, current_user.id, page, size)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    if total == 0:
        return {"items": [], "total": 0}
    return {"items": posts, "total": total}