from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi.params import Query

from app.core.database import get_db
from app.api.dependencies import get_current_user
from app.models.user import User

router = APIRouter(prefix="/interactions", tags=["interactions"])

# 点赞文章
@router.post("/likes/posts/{post_id}")
async def like_post(post_id: int, db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    pass