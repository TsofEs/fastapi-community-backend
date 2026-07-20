from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi.params import Query
from typing import Optional

from app.core.database import get_db
from app.api.dependencies import get_current_user
from app.models.user import User
from app.schemas import post_schema
from app.repositories.post_repo import PostRepository
from app.services.post_service import PostService

router = APIRouter(prefix="/posts", tags=["posts"])

post_repo = PostRepository()
post_service = PostService(post_repo)

# 创建文章
@router.post("/", response_model=post_schema.PostResponse)
async def create_post(post_in: post_schema.PostCreate, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        post = await post_service.create_post(db, current_user, post_in)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return post_schema.PostCreateResponse.model_validate(post)

# 获取文章列表
@router.get("/")#, response_model=list[post_schema.PostResponse])
async def get_posts(
     
    db: AsyncSession = Depends(get_db),
    skip: int = Query(0, ge=0, description="跳过的记录数"),
    limit: int = Query(20, ge=1, le=100, description="每页记录数"),
    search: Optional[str] = Query(None, description="标题关键词")
):
    pass