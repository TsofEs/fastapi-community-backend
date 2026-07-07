from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional

from app.repositories import user_repo
from app.models.user import User
from app.schemas import user_schema
from app.core import security

async def create_user(db: AsyncSession, user_in: user_schema.UserCreate) -> User:
    # 重复注册检查，抛出 ValueError
    is_registered = await user_repo.is_registered(db, user_in.user_name, user_in.email, user_in.mobile_number)
    if is_registered:
        raise ValueError("用户名/邮箱/手机号已存在")
    
    # 创建新用户
    hashed_pw = security.hash_password(user_in.password)
    user = await user_repo.create_user(db, user_in.user_name, user_in.email, hashed_pw, user_in.mobile_number)
    await db.commit()
    return user

# ====获取用户====
# 通过id获取用户
async def get_user_by_id(db: AsyncSession, user_id: int) -> Optional[User]:
    return await user_repo.get_user_by_id(db, user_id)

# 通过邮箱获取用户
async def get_user_by_email(db: AsyncSession, email: str) -> Optional[User]:
    return await user_repo.get_user_by_email(db, email)

# 通过用户名获取用户
async def get_user_by_user_name(db: AsyncSession, user_name: str) -> Optional[User]:
    
    return await user_repo.get_user_by_user_name(db, user_name)

# 用户登录验证
async def authenticate_user(db: AsyncSession, user_in: user_schema.UserLogin) -> User | None:
    user = await get_user_by_email(db, user_in.identifier)
    if user is None:
        user = await get_user_by_user_name(db, user_in.identifier)
    if user is None:
        raise ValueError("用户/邮箱/密码错误")
    if not security.verify_password(user_in.password, user.hashed_password):
        raise ValueError("用户/邮箱/密码错误")
    return user