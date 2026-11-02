import jwt, re
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional
from typing_extensions import Literal
from datetime import datetime, timezone
from pydantic import EmailStr
from qcloud_cos import CosS3Client
from fastapi import UploadFile

from app.repositories.user_repo import UserRepository
from app.models.user import User, AccountStatus
from app.schemas import user_schema
from app.core import security
from app.core.redis_client import redis_client
from qcloud_cos import CosS3Client


class UserService:
    # 初始化
    def __init__(self, user_repo: UserRepository):
        self.user_repo = user_repo
    async def create_user(self, db: AsyncSession, user_in: user_schema.UserCreate) -> User:
        # 重复注册检查，抛出 ValueError
        is_registered = await self.user_repo.is_registered(db, user_in.user_name, user_in.email, user_in.mobile_number)
        if is_registered:
            raise ValueError("用户名/邮箱/手机号已存在")
        
        
        # 创建新用户
        hashed_pw = security.hash_password(user_in.password)
        user = await self.user_repo.create_user(db, user_in.user_name, user_in.email, hashed_pw, user_in.mobile_number)
        await db.commit()
        return user


    # 获取用户
    # 获取所有用户
    async def get_user(
            self,
            db: AsyncSession, 
            identifier: int | str, 
            by: Literal["id","user_name","email"] = "id"
            
    ) -> Optional[User]:
        # 根据参数选择数据层调用方法
        if by == "id":
            user = await self.user_repo.get_user_by_id(db, identifier)
        elif by == "user_name":
            user = await self.user_repo.get_user_by_user_name(db, identifier)
        elif by == "email":
            user = await self.user_repo.get_user_by_email(db, identifier)
        else:
            raise ValueError(f"Invalid 'by' value: {by}")

        return user

    # 获取活跃用户
    async def get_user_active(self, db: AsyncSession, identifier: int| str, by: Literal["id","user_name","email"] = "id") -> User | None:
        user = await self.get_user(db, identifier, by)
        if user.status != AccountStatus.ACTIVE:
            return None
        return user
    # 获取未删除用户（活跃+冻结）
    async def get_user_exist(self, db: AsyncSession, identifier: int | str, by: Literal["id","user_name","email"] = "id") -> User | None:
        user = await self.get_user(db, identifier, by)
        if user.status == AccountStatus.DELETED:
            return None
        return user

    """# 通过邮箱获取用户
    async def get_user_by_email(db: AsyncSession, email: str) -> Optional[User]:
        return await user_repo.get_user_by_email(db, email)

    # 通过用户名获取用户
    async def get_user_by_user_name(db: AsyncSession, user_name: str) -> Optional[User]:
        
        return await user_repo.get_user_by_user_name(db, user_name)
    """
    # 用户登录验证
    async def authenticate_user(self, db: AsyncSession, user_in: user_schema.UserLogin) -> User | None:
        # 依次选择数据层调用方法尝试获取用户
        user = await self.get_user(db, user_in.identifier, by="user_name")
        if user is None:
            email = user_in.identifier.lower()
            user = await self.get_user(db, email, by="email")
        # 用户不存在，抛出 ValueError
        if user is None:
            print(f"用户不存在: {user_in.identifier}")
            raise ValueError("用户/邮箱/密码错误")
        # 密码错误，抛出 ValueError
        if not security.verify_password(user_in.password, user.hashed_password):
            raise ValueError("用户/邮箱/密码错误")
        # 账户冻结，抛出 ValueError
        if user.status == AccountStatus.INACTIVE:
            raise ValueError("用户已冻结")
        # 账户已删除，抛出 ValueError
        if user.status == AccountStatus.DELETED:
            raise ValueError("用户不存在")
        return user

    # 创建用户 jwt
    async def create_user_session(self, db: AsyncSession, user: User) -> tuple[str, str]:
        
        access_token = security.generate_access_token(user.id, user.token_version)
        refresh_token = security.generate_refresh_token(user.id)
        token_hash = security.hash_refresh_token(refresh_token)
        await self.user_repo.save_refresh_token(db, user.id, token_hash)
        await db.commit()
        return access_token, refresh_token

    # 检查 token 是否在黑名单中
    async def is_blacklisted(self, token_jti: str) -> bool:
    
        return await self.user_repo.is_blacklisted(token_jti)
    # 检查 token 版本
    async def check_token_version(self, db: AsyncSession, user_id: int, token_version: int) -> bool:
        return await self.user_repo.check_token_version(db, user_id, token_version)

    # refresh_token 轮换
    async def renew_refresh_token(self, db: AsyncSession, refresh_token: str) -> tuple[str, str]:
        # 1. 对 refresh_token 进行解码
        try:
            payload = security.decode_refresh_token(refresh_token)
        except jwt.ExpiredSignatureError:
            raise ValueError("Refresh_token_Expired")
        except jwt.PyJWTError:
            raise ValueError("Refresh_token_Invalid")
        user_id = int(payload.get("sub"))
        if not user_id:
            raise ValueError("Refresh_token_Invalid")
        
        # 2. 检验合法性
        user = await self.get_user(db, user_id, by="id")
        if user is None or user.status != AccountStatus.ACTIVE:
            raise ValueError("Account_Disabled")
        
        # 3. 对 refresh_token 进行 hash 并查询数据库进行验证
        token_hash = security.hash_refresh_token(refresh_token)
        record = await self.user_repo.get_refresh_token(db, token_hash)
        if record is None:
            raise ValueError("Refresh_token_Invalid")
        if record.expired_at < datetime.now(timezone.utc):
            raise ValueError("Refresh_token_Expired")
        # 检测重放攻击并处理: 撤销用户所有 refresh_token， 更新 token_version
        if record.is_revoked:
            
            await self.user_repo.revoke_all_refresh_tokens(db, user_id)
            await self.user_repo.increment_token_version(db, user_id)
            await db.commit()
            raise ValueError("Refresh_token_Revoked")
        
        # 4. 撤销旧 refresh_token
        await self.user_repo.revoke_refresh_token(db, record)

        # 5. 创建新的 tokens 并保存到数据库
        new_access_token = security.generate_access_token(user_id, user.token_version)
        new_refresh_token = security.generate_refresh_token(user_id)
        new_token_hash = security.hash_refresh_token(new_refresh_token)
        
        await self.user_repo.save_refresh_token(db, user_id, new_token_hash)
        await db.commit()

        return new_access_token, new_refresh_token

    # 用户退出登录
    async def logout(self, db: AsyncSession, access_token: Optional[str] = None, refresh_token: Optional[str] = None) -> None:
        # 1. 对 token 进行解码并加入 redis 黑名单
        if access_token:
            try:
                payload = security.decode_access_token(access_token)
                token_jti = payload.get("jti")
                exp = payload.get("exp")
                if token_jti and exp:
                    now = int(datetime.now(timezone.utc).timestamp())
                    ttl = exp - now
                    if ttl >0:
                        await self.user_repo.blacklist_token(token_jti, ttl)
            except jwt.PyJWTError:
                pass

        # 2. 撤销 refresh_token
        if refresh_token:        
            token_hash = security.hash_refresh_token(refresh_token)
            record = await self.user_repo.get_refresh_token(db, token_hash)
            await self.user_repo.revoke_refresh_token(db, record)
            await db.commit()

    # 修改用户信息
    async def update_user_info(self, db: AsyncSession, user: User, user_in: user_schema.UpdateUser, cos_client: Optional[CosS3Client] | None, avatar_file: Optional[UploadFile] | None):
        
        update_data = dict()
        data_in = user_in.model_dump()
        if data_in:
            # 1. 判断是否修改 email 字段
            if data_in.get("email"):
                update_data["email"] = user_in.email
            # 2. 判断是否修改 user_name 字段
            if data_in.get("user_name"):
                update_data["user_name"] = user_in.user_name
            # 3. 判断是否修改 mobile_number 字段: 字段存在
            if "mobile_number" in data_in:
                if data_in["mobile_number"] == "":
                    update_data["mobile_number"] = None
                #elif not re.match(r"^1[3-9]\d{9}$", user_in.mobile_number):
                    #raise ValueError("手机号格式错误")
                update_data["mobile_number"] = user_in.mobile_number
            # 4. 判断请求的内容是否已占用
            is_occupied = await self.user_repo.is_occupied(db, user.id, update_data)
            if is_occupied:
                raise ValueError("该用户名/邮箱/手机号已存在")
        if avatar_file:
            update_data["avatar_file"] = avatar_file
        # 5. 更新数据库
        update_user = await self.user_repo.update_user_info(db, user.id, cos_client, update_data)
        await db.commit()

        return update_user


    # 更新用户统计数据
    async def refresh_user_stats(self, db, user_id: int) -> User | None:
        # 统计并更新 User 表中发帖数，收藏数，粉丝数，关注数字段
        posts_count = await self.user_repo.count_user_posts(db, user_id)
        bookmarks_count = await self.user_repo.count_user_bookmarks(db, user_id)
        followers_count = await self.user_repo.count_user_followers(db, user_id)
        followings_count = await self.user_repo.count_user_followings(db, user_id)
        user = await self.user_repo.refresh_user_stats(db, user_id, posts_count, bookmarks_count, followers_count, followings_count)
        await db.commit()
        return user

    # 获取用户信息 + redis 缓存
    async def get_user_info(self, user_id: int, db: AsyncSession) -> user_schema.UserInfo | None:
        user = await self.user_repo.get_user_info(db, user_id)
        return user

    # 用户注销账号
    async def user_close_account(self, db: AsyncSession, user_id: int) -> None:
        await self.user_repo.user_close_account(db, user_id)
        await db.commit()