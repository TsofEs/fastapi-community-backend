from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import APIRouter, Depends, HTTPException, status, Query, UploadFile, File, Form
from pydantic import EmailStr
from typing import Literal, Optional
from qcloud_cos import CosS3Client
from arq import ArqRedis

from app.api.dependencies import get_current_user, get_cos_client_dep, get_arq_pool
from app.models.user import User, AccountStatus, UserRole
from app.schemas.user_schema import UserInfo, UpdateUser
from app.core.database import get_db
from app.repositories.user_repo import UserRepository
from app.services.user_service import UserService
from app.schemas.post_schema import PostList
from app.repositories.post_repo import PostRepository
from app.services.post_service import PostService
from app.core.redis_client import redis_client
from app.core.config import settings

router = APIRouter(prefix="/user", tags=["user"])

user_service = UserService(user_repo=UserRepository())
post_service = PostService(post_repo=PostRepository())

# 查看当前用户信息
@router.get("/")
async def get_current_user_info(current_user: User = Depends(get_current_user)):

    return UserInfo.model_validate(current_user)

# 修改用户信息
@router.patch("/modify", response_model=UserInfo)
async def update_current_user_info(
    current_user: User = Depends(get_current_user), 
    db: AsyncSession = Depends(get_db), 
    user_name: Optional[str] = Form(None),
    email: Optional[EmailStr] = Form(None),
    mobile_number: Optional[str] = Form(None),
    avatar_file: Optional[UploadFile] = File(None),
    cos_client: Optional[CosS3Client] = Depends(get_cos_client_dep)
):
    
    user_in = UpdateUser(
        email=email,
        mobile_number=mobile_number,
        user_name=user_name
    )

    if avatar_file:
        if avatar_file.size > 1024 * 1024 * 2:
            raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="文件大小不能超过2MB")
    try:
        user = await user_service.update_user_info(db, current_user, user_in, cos_client, avatar_file)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    return UserInfo.model_validate(user)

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
async def user_close_account(db: AsyncSession = Depends(get_db), current_user: User = Depends(get_current_user), arq_pool: ArqRedis = Depends(get_arq_pool)):
    try:
        await user_service.user_close_account(db, current_user.id, arq_pool)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))
    return {f"账号已注销，账号ID: {current_user.id}"}

# 管理员封禁/解封用户
@router.patch("/admin/users/{user_id}/status")
async def admin_update_user_status(
    user_id: int,
    to_status: Literal[AccountStatus.INACTIVE, AccountStatus.ACTIVE],
    detail: str = Query(None, min_length=3, max_length=100, description="操作原因"),
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(get_current_user),
    arq_pool: ArqRedis = Depends(get_arq_pool)
):
    user = await user_service.admin_update_user_status(db, admin, user_id, to_status, detail, arq_pool)
    return {"message": f"用户名：{user.user_name}，ID：{user.id}账号状态已更新为：{to_status.value}"}


# 超级管理员授予/取消管理员权限
@router.patch("/admin/users/{user_id}/role")
async def admin_update_user_role(
    user_id: int,
    role: Literal[UserRole.MEMBER, UserRole.ADMIN],
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    arq_pool: ArqRedis = Depends(get_arq_pool)
):
    user = await user_service.super_admin_update_user_role(db, current_user, user_id, role, arq_pool)
    return {"message": f"管理员权限变更，用户名：{user.user_name}，角色已更新为：{role.value}"}