from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi.params import Query

from app.core.database import get_db
from app.api.dependencies import get_current_user
from app.models.user import User
from app.repositories.interaction_repo import InteractionRepository
from app.services.interaction_service import InteractionService

router = APIRouter(prefix="/interactions", tags=["interactions"])

interaction_repo = InteractionRepository()
interaction_service = InteractionService(interaction_repo)

# 点赞文章
@router.post("/likes/posts/{post_id}")
async def like_post(post_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    try:
        is_liked = await interaction_service.toggle_like(db, "post", post_id, current_user.id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return {"post_is_liked": is_liked}

# 取消点赞文章
@router.delete("/likes/posts/{post_id}")
async def cancel_like_post(post_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    try:
        is_liked = await interaction_service.toggle_like(db, "post", post_id, current_user.id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return {"post_is_liked": is_liked}

# 点赞评论
@router.post("/likes/comments/{comment_id}")
async def like_comment(comment_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    try:
        is_liked = await interaction_service.toggle_like(db, "comment", comment_id, current_user.id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return {"comment_is_liked": is_liked}

# 取消点赞评论
@router.delete("/likes/comments/{comment_id}")
async def cancel_like_comment(comment_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    try:
        is_liked = await interaction_service.toggle_like(db, "comment", comment_id, current_user.id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return {"comment_is_liked": is_liked}

# 关注用户
@router.post("/follow/{following_id}")
async def follow_user(following_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    try:
        is_followed = await interaction_service.toggle_follow(db, current_user.id, following_id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return {"user_is_followed": is_followed}

# 取消关注用户
@router.delete("/follow/{following_id}")
async def cancel_follow_user(following_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    try:
        is_followed = await interaction_service.toggle_follow(db, current_user.id, following_id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return {"user_is_followed": is_followed}

# 收藏文章
@router.post("/bookmarks/posts/{post_id}")
async def bookmark_post(post_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    try:
        is_bookmarked = await interaction_service.toggle_bookmark(db, post_id, current_user.id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return {"post_is_bookmarked": is_bookmarked}

# 取消收藏文章
@router.delete("/bookmarks/posts/{post_id}")
async def cancel_bookmark_post(post_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    try:
        is_bookmarked = await interaction_service.toggle_bookmark(db, post_id, current_user.id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return {"post_is_bookmarked": is_bookmarked}

# 用户关注列表
@router.post("/followings/{user_id}")
async def get_followings(
    user_id: int, 
    db: AsyncSession = Depends(get_db), 
    page: int = Query(1, ge=1, description="当前页码"), 
    limit: int = Query(20, ge=1, le=100, description="每页记录数")
):
    skip = (page - 1) * limit
    try:
        following_list, total = await interaction_service.get_following_list(db, user_id, skip, limit)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return {"page": page, "total": total, "following_list": following_list}

# 用户粉丝列表
@router.post("/followers/{user_id}")
async def get_followers(
    user_id: int, 
    db: AsyncSession = Depends(get_db), 
    page: int = Query(1, ge=1, description="当前页码"), 
    limit: int = Query(20, ge=1, le=100, description="每页记录数")
):
    skip = (page - 1) * limit
    try:
        follower_list, total = await interaction_service.get_follower_list(db, user_id, skip, limit)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return {"page": page, "total": total, "follower_list": follower_list}
