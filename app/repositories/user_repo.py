from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional

from app.models.user import User

# 重复注册检查:用户名、邮箱、手机号
async def is_registered(db: AsyncSession, user_name: Optional[str] = None, email: Optional[str] = None, mobile_number: Optional[str] = None) -> bool:
    existing = await db.execute( select(User).where((User.user_name == user_name) | (User.email == email) | (User.mobile_number == mobile_number)))
    return existing.scalar_one_or_none() is not None

# 创建新用户
async def create_user(db: AsyncSession, user_name: str, email: str, hashed_password: str, mobile_number: Optional[str] = None) -> User:
    user = User(
        user_name=user_name, 
        email=email, 
        hashed_password=hashed_password,
        mobile_number=mobile_number
    )
    db.add(user)
    await db.flush()
    await db.refresh(user)
    return user

# ====获取用户====
# 通过id获取用户
async def get_user_by_id(db: AsyncSession, user_id: int) -> Optional[User]:
    return await db.get(User, user_id)

# 通过邮箱获取用户
async def get_user_by_email(db: AsyncSession, email: str) -> Optional[User]:
    result = await db.execute(select(User).where(User.email == email))
    return result.scalar_one_or_none()

# 通过用户名获取用户
async def get_user_by_user_name(db: AsyncSession, user_name: str) -> Optional[User]:
    result = await db.execute(select(User).where(User.user_name == user_name))
    return result.scalar_one_or_none()