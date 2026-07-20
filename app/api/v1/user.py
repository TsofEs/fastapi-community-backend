from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import EmailStr

from app.api.dependencies import get_current_user
from app.models.user import User
from app.schemas.user_schema import UserInfo, UpdateUser
from app.core.database import get_db
from app.services import user_service

router = APIRouter(prefix="/user", tags=["profile"])

# 查看个人信息
@router.get("/")
async def get_current_user_info(current_user: User = Depends(get_current_user)):
    return UserInfo.model_validate(current_user)

# 修改个人信息
@router.patch("/modify", response_model=UserInfo)
async def update_current_user_info(user_in: UpdateUser, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    # 检查请求数据格式
    if "user_name" in user_in.model_fields_set and user_in.user_name != "" and len(user_in.user_name) < 3:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="用户名长度不能小于3")
    if "email" in user_in.model_fields_set and user_in.email is not None and user_in.email != "" and user_in.email and not isinstance(user_in.email, EmailStr):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="邮箱格式错误")
    try:
        user = await user_service.update_user_info(db, current_user, user_in)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    return UserInfo.model_validate(user)