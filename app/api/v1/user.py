from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import APIRouter, Depends, HTTPException, status, Query, UploadFile, File
from pydantic import EmailStr
from typing import Literal, Optional
import time
from qcloud_cos import CosS3Client

from app.api.dependencies import get_current_user, get_cos_client_dep
from app.models.user import User
from app.schemas.user_schema import UserInfo, UpdateUser
from app.core.database import get_db
from app.services import user_service
from app.schemas.post_schema import PostList
from app.repositories.post_repo import PostRepository
from app.services.post_service import PostService
from app.core.redis_client import redis_client
from app.core.config import settings

router = APIRouter(prefix="/user", tags=["profile"])

post_repo = PostRepository()
post_service = PostService(post_repo)

# 查看当前用户信息
@router.get("/")
async def get_current_user_info(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        user = await user_service.refresh_user_stats(db, current_user.id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return UserInfo.model_validate(user)

# 修改用户信息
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

# 上传/修改头像
@router.post("/me/avatar")
async def upload_avatar(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    cos_client: CosS3Client = Depends(get_cos_client_dep),
    db: AsyncSession = Depends(get_db)
):
    if file.size > 1024 * 1024 * 2:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="文件大小不能超过2MB")
    try:
        avatar_key = f"avatars/{current_user.id}_{int(time.time())}.{file.filename.split('.')[-1]}"
        current_user.avatar_key = avatar_key
        await redis_client.delete(f"user:{current_user.id}")
        # 上传新头像至 COS
        cos_client.put_object(
            Bucket=settings.cos_bucket,
            Key=avatar_key,
            Body=file.file,
            ContentType=file.content_type
        )
        await db.commit()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    return {"message": "头像修改成功"}


# 查询用户发帖列表
@router.get("/posts", response_model=PostList)
async def get_current_user_posts(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    page: int = Query(1, ge=1, description="当前页码"),
    limit: int = Query(20, ge=1, le=100, description="每页记录数"),    
    sorted_by: Literal["created_at", "last_comment_time"] = "created_at",
    sort_order: Literal["asc", "desc"] = "desc"
) -> PostList | None:
    skip = (page - 1) * limit
    try:        
        postlist = await post_service.get_posts(db, None,current_user.id, None, None, skip, limit, sorted_by, sort_order)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return PostList.model_validate(postlist)

# 查看其它用户信息
@router.get("/{user_id}")
async def get_user_info(user_id: int, db: AsyncSession = Depends(get_db), cos_client: CosS3Client = Depends(get_cos_client_dep)):
    try:
        user = await user_service.get_user_info(db, user_id)
        avatar_url = None
        if user.avatar_key:
            cache_key = f"avatar_url:{user.id}:{user.avatar_key}"
            cached_avatar_url = await redis_client.get(cache_key)
            if cached_avatar_url:
                avatar_url = cached_avatar_url
            else:
                avatar_url = cos_client.get_presigned_url(
                    Method='GET',
                    Bucket=settings.cos_bucket,
                    Key=user.avatar_key,
                    Expired=3600
                )
                await redis_client.setex(cache_key, 3600, avatar_url)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    result = user.model_dump()
    result.update({"avatar_url": avatar_url})
    return result

# 用户注销账号
@router.post("/close")
async def user_close_account(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user)):
    try:
        await user_service.user_close_account(db, current_user.id)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return {f"账号已注销，账号ID: {current_user.id}"}