import json, time
from fastapi import UploadFile, File
from sqlalchemy import select, update, or_, func
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional
from datetime import datetime, timedelta, timezone
from qcloud_cos import CosS3Client

from app.models.user import User, AccountStatus
from app.models.refresh_token import RefreshToken
from app.models.post import Post, PostStatus
from app.core import security, config
from app.core.redis_client import redis_client
from app.models.association import user_bookmark, user_follows
from app.schemas.user_schema import UserInfo

BLACKLIST_KEY_PREFIX = "blacklist"

class UserRepository:
    # 重复注册检查:用户名、邮箱、手机号
    async def is_registered(self, db: AsyncSession, user_name: Optional[str] = None, email: Optional[str] = None, mobile_number: Optional[str] = None) -> bool:
        # 只检查非空字段，判断各字段非空时分别添加条件
        conditions = []
        if user_name is not None:
            conditions.append(User.user_name == user_name)
        if email is not None:
            conditions.append(User.email == email)
        if mobile_number is not None and mobile_number != "":
            conditions.append(User.mobile_number == mobile_number)
        if not conditions:
            return False
        # 执行查询
        
        existing = await db.execute(select(User).where(or_(*conditions)))
        return existing.scalar_one_or_none() is not None

    # 更改信息重复性检查：用户名、邮箱、手机号
    async def is_occupied(self, db: AsyncSession, user_id: int, unique_data: dict) -> bool:
        # 检查非空字段，判断各字段非空时分别添加条件
        conditions = []
        if unique_data.get("user_name"):
            conditions.append(User.user_name == unique_data["user_name"])
        if unique_data.get("email"):
            conditions.append(User.email == unique_data["email"])
        if unique_data.get("mobile_number"):
            conditions.append(User.mobile_number == unique_data["mobile_number"])
        if not conditions:
            return False
        # 执行查询, 不包含该用户信息
        existing = await db.execute(select(User).where(or_(*conditions), User.id != user_id))
        return existing.scalar_one_or_none() is not None

    # 创建新用户
    async def create_user(self, db: AsyncSession, user_name: str, email: str, hashed_password: str, mobile_number: Optional[str] = None) -> User:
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
    async def get_user_by_id(self, db: AsyncSession, user_id: int) -> Optional[User]:

        return await db.get(User, user_id)

    # 通过邮箱获取用户
    async def get_user_by_email(self, db: AsyncSession, email: str) -> Optional[User]:
        result = await db.execute(select(User).where(User.email == email))
        return result.scalar_one_or_none()

    # 通过用户名获取用户
    async def get_user_by_user_name(self, db: AsyncSession, user_name: str) -> Optional[User]:
        result = await db.execute(select(User).where(User.user_name == user_name))
        return result.scalar_one_or_none()

    # 创建 refresh_token
    async def save_refresh_token(self, db: AsyncSession, user_id: int, token_hash: str, expires_delta: timedelta | None = None) -> RefreshToken:
        refresh_token = RefreshToken(
            user_id=user_id,
            token_hash=token_hash,
            expired_at=datetime.now(timezone.utc) + (expires_delta or timedelta(days=config.settings.refresh_token_expire_days))
        )
        db.add(refresh_token)
        await db.flush()
        await db.refresh(refresh_token)
        return refresh_token

    # 查询 refresh_token
    async def get_refresh_token(self, db: AsyncSession, token_hash: str) -> RefreshToken | None:
        result = await db.execute(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
        return result.scalar_one_or_none()

    # 对 refresh_token 执行revoke
    async def revoke_refresh_token(self, db: AsyncSession, refresh_token: RefreshToken) -> None:
        refresh_token.is_revoked = True
        await db.flush()
    # 吊销用户所有 refresh_token
    async def revoke_all_refresh_tokens(self, db: AsyncSession, user_id: int) -> None:
        await db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user_id)
            .values(is_revoked=True)
        )
        
        await db.flush()

    # 更新 token_version
    async def increment_token_version(self, db: AsyncSession, user_id: int) -> None:
        await db.execute(
            update(User)
            .where(User.id == user_id)
            .values(token_version=User.token_version + 1)
        )
        await db.flush()

    # 检查 token 黑名单
    async def is_blacklisted(self, token_jti: str) -> bool:
        
    
        result = await redis_client.get(f"blacklist: {token_jti}") 
        return result is not None

    # 检查 token 版本
    async def check_token_version(self, db: AsyncSession, user_id: int, token_version: int) -> bool:
        result = await db.execute(
            select(User.token_version)
            .where(User.id == user_id)
        )
        return result.scalar_one_or_none() == token_version

    # 加入 token 黑名单
    async def blacklist_token(self, token_jti: str, ttl: int) -> None:
        blacklist_key = f"{BLACKLIST_KEY_PREFIX}: {token_jti}"
        await redis_client.setex(blacklist_key, ttl, "1")

    # 更新用户信息
    async def update_user_info(self, db: AsyncSession, user_id: int, cos_client: Optional[CosS3Client] | None, update_data: dict) -> User:

        # 处理头像文件
        if "avatar_file" in update_data:
            avatar_file = update_data.pop("avatar_file")
            avatar_key = f"avatars/{user_id}_{int(time.time())}.{avatar_file.filename.split('.')[-1]}"
            update_data["avatar_key"] = avatar_key
            # 上传新头像至 COS
            cos_client.put_object(
                Bucket=config.settings.cos_bucket,
                Key=avatar_key,
                Body=avatar_file.file,
                ContentType=avatar_file.content_type
            )
        update_data["updated_at"] = datetime.now(timezone.utc)
        result = await db.execute(
            update(User)
            .where(User.id == user_id)
            .values(update_data)
            .returning(User)
        )
        user = result.scalar_one_or_none()

        await db.flush()
        await db.refresh(user)
        cache_key = f"user: {user_id}"
        await redis_client.delete(cache_key)
        return user

    # 发帖时增加用户发帖数量
    async def increase_posts_count(self, db: AsyncSession, user_id: int) -> None:
        await db.execute(update(User).where(User.id == user_id).values(posts_count = User.posts_count + 1))
        await db.flush()

    # 删贴时减少用户发帖数量
    async def decrease_posts_count(self, db: AsyncSession, user_id: int) -> None:
        await db.execute(update(User).where(User.id == user_id).values(posts_count = User.posts_count - 1))
        await db.flush()

    # 删贴时减少用户收藏数量
    async def decrease_bookmarks_count(self, db: AsyncSession, post_id: int) -> None:
        user_search = await db.execute(select(user_bookmark.c.user_id).where(user_bookmark.c.post_id == post_id))
        user_ids = user_search.scalars().all()
        await db.execute(update(User).where(User.id.in_(user_ids)).values(bookmarks_count = User.bookmarks_count - 1))
        await db.flush()

    # 恢复文章时增加用户收藏数量
    async def increase_bookmarks_count(self, db: AsyncSession, post_id: int) -> None:
        user_search = await db.execute(select(user_bookmark.c.user_id).where(user_bookmark.c.post_id == post_id))
        user_ids = user_search.scalars().all()
        await db.execute(update(User).where(User.id.in_(user_ids)).values(bookmarks_count = User.bookmarks_count + 1))
        await db.flush()


    # 实时查询用户发帖数
    async def count_user_posts(self, db: AsyncSession, user_id: int) -> int:
        result = await db.execute(select(func.count()).where(Post.author_id == user_id, Post.post_status.in_([PostStatus.PUBLISHED, PostStatus.LOCKED])))
        return result.scalar_one_or_none()

    # 实时查询用户粉丝数
    async def count_user_followers(self, db: AsyncSession, user_id: int) -> int:
        result = await db.execute(select(func.count()).where(user_follows.c.following_id == user_id))
        return result.scalar_one_or_none()

    # 实时查询用户关注数
    async def count_user_followings(self, db: AsyncSession, user_id: int) -> int:
        result = await db.execute(select(func.count()).where(user_follows.c.follower_id == user_id))
        return result.scalar_one_or_none()

    # 实时查询用户收藏数
    async def count_user_bookmarks(self, db: AsyncSession, user_id: int) -> int:
        result = await db.execute(select(func.count()).where(user_bookmark.c.user_id == user_id))
        return result.scalar_one_or_none()

    # 更新用户统计信息
    async def refresh_user_stats(
            self,
            db: AsyncSession, 
            user_id: int, 
            posts_count: Optional[int] = None, 
            bookmarks_count: Optional[int] = None,
            followers_count: Optional[int] = None,
            followings_count: Optional[int] = None
    ) -> User | None:
        fields = {
            "posts_count": posts_count,
            "bookmarks_count": bookmarks_count,
            "followers_count": followers_count,
            "followings_count": followings_count
        }
        refresh_data = { k: v for k, v in fields.items() if v is not None }

        result = await db.execute(
            update(User)
            .where(User.id == user_id)
            .values(refresh_data)
            .returning(User)
        )

        user = result.scalar_one_or_none()
        await db.flush()
        return user

    # 获取用户信息 + redis 缓存
    async def get_user_info(self, user_id: int, db: AsyncSession):
        cache_key = f"user:{user_id}"
        cached = await redis_client.get(cache_key)
        if cached is not None:
            await redis_client.expire(cache_key, 600)
            user_info = json.loads(cached)
            return UserInfo.model_validate(user_info)
        user = await db.get(User, user_id)
        if not user:
            return None
        user_info = UserInfo.model_validate(user).model_dump()
        await redis_client.setex(cache_key, 600, json.dumps(user_info))
        return UserInfo.model_validate(user)

    # 用户注销账号
    async def user_close_account(self, db: AsyncSession, user_id: int):
        await db.execute(update(User).where(User.id == user_id).values(status=AccountStatus.DELETED, deleted_at=datetime.now(timezone.utc)))
        await db.flush()