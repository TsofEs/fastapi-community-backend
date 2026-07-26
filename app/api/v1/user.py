from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import APIRouter, Depends, HTTPException, status, Query
from pydantic import EmailStr
from typing import Literal, Optional

from app.api.dependencies import get_current_user
from app.models.user import User
from app.schemas.user_schema import UserInfo, UpdateUser
from app.core.database import get_db
from app.services import user_service
from app.schemas.post_schema import PostList
from app.repositories.post_repo import PostRepository
from app.services.post_service import PostService

router = APIRouter(prefix="/user", tags=["profile"])

post_repo = PostRepository()
post_service = PostService(post_repo)

# 查看个人信息
@router.get("/")
async def get_current_user_info(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        user = await user_service.refresh_user_stats(db, current_user.id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return UserInfo.model_validate(user)

# 修改个人信息
@router.patch("/modify", response_model=UserInfo)
async def update_current_user_info(user_in: UpdateUser, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    # 检查请求数据格式/待移入业务层
    if "user_name" in user_in.model_fields_set and user_in.user_name != "" and len(user_in.user_name) < 3:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="用户名长度不能小于3")
    if "email" in user_in.model_fields_set and user_in.email is not None and user_in.email != "" and user_in.email and not isinstance(user_in.email, EmailStr):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="邮箱格式错误")
    try:
        user = await user_service.update_user_info(db, current_user, user_in)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    return UserInfo.model_validate(user)

# 查询用户发帖列表
@router.get("/posts", response_model=PostList)
async def get_current_user_posts(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    skip: int = Query(0, ge=0, description="跳过的记录数"),
    limit: int = Query(20, ge=1, le=100, description="每页记录数"),    
    sorted_by: Literal["created_at", "last_comment_time"] = "created_at",
    sort_order: Literal["asc", "desc"] = "desc"
) -> PostList | None:
    
    try:
        postlist = await post_service.get_posts_by_author(db, current_user.id, skip, limit, sorted_by, sort_order)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return PostList.model_validate(postlist)