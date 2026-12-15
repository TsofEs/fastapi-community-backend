import jwt
import secrets
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional
from typing_extensions import Literal
from datetime import datetime, timezone
from qcloud_cos import CosS3Client
from fastapi import UploadFile
from arq import ArqRedis

from app.repositories.user_repo import UserRepository
from app.models.user import User, AccountStatus, UserRole
from app.schemas import user_schema
from app.core import security
from app.core.redis_client import redis_client
from app.exceptions import BadRequestError, UnauthorizedError, NotFoundError, PermissionError
from qcloud_cos import CosS3Client

EMAIL_VERIFICATION_CODE_KEY_PREFIX = "email_verification_code"          #邮箱验证码缓存键
EMAIL_SEND_LIMIT_KEY_PREFIX = "email_rate_limit:send_email_code"        #按邮箱对验证码发送限流键
IP_SEND_LIMIT_KEY_PREFIX = "ip_rate_limit:send_email_code"              #按IP对验证码发送限流键
EMAIL_VERIFY_LIMIT_KEY_PREFIX = "email_rate_limit:verify_email_code"    #按邮箱对验证码验证限流键
IP_VERIFY_LIMIT_KEY_PREFIX = "ip_rate_limit:verify_email_code"          #按IP对验证码验证限流键

class UserService:
    # 初始化
    def __init__(self, user_repo: UserRepository):    # 依赖注入数据层
        self.user_repo = user_repo

    def is_admin_or_above(self, role: UserRole) -> bool:
        return role in (UserRole.ADMIN, UserRole.SUPER_ADMIN)

    # 生成验证码
    def generate_verification_code(self, length: int = 6) -> str:
        return f"{secrets.randbelow(10 ** length):0{length}d}"

    # 按邮箱对验证码发送限流
    async def check_email_send_limit(self, email: str, max_count: int = 5):
        cache_key = f"{EMAIL_SEND_LIMIT_KEY_PREFIX}:{email}"
        count = await redis_client.incr(cache_key)
        if count == 1:
            await redis_client.expire(cache_key, 300)

        return count <= max_count
    # 按 IP 对验证码发送限流
    async def check_ip_send_limit(self, ip: str, max_count: int = 20):
        cache_key = f"{IP_SEND_LIMIT_KEY_PREFIX}:{ip}"
        count = await redis_client.incr(cache_key)
        if count == 1:
            await redis_client.expire(cache_key, 3600)

        return count <= max_count
    # 按邮箱检查验证码验证次数
    async def check_email_verify_limit(self, email: str, max_count: int = 5):
        code_key = f"{EMAIL_VERIFICATION_CODE_KEY_PREFIX}:{email}"
        email_limit_key = f"{EMAIL_VERIFY_LIMIT_KEY_PREFIX}:{email}"
        count = await redis_client.incr(email_limit_key)
        if count == 1:
            ttl = await redis_client.ttl(code_key)
            if ttl > 0:
                await redis_client.expire(email_limit_key, ttl)
            else:
                await redis_client.expire(email_limit_key, 300)
        if count > max_count:
            await redis_client.delete(code_key)
            return False
        return True
    # 按 IP 检查验证码验证次数
    async def check_ip_verify_limit(self, ip: str, max_count: int = 30):
        cache_key = f"{IP_VERIFY_LIMIT_KEY_PREFIX}:{ip}"
        count = await redis_client.incr(cache_key)
        if count == 1:
            await redis_client.expire(cache_key, 900)
        return count <= max_count

    async def send_email_verification_code(self, db: AsyncSession, email: str, arq_pool: ArqRedis, ip: str):
        # 1. 检查邮箱是否已注册
        email_data = {"email": email}
        is_registered = await self.user_repo.is_registered(db, email_data)
        if is_registered:
            raise BadRequestError("邮箱已占用")

        # 2. 邮箱限流检查
        email_send_limit_count = 5
        ip_send_limit_count = 20
        email_send_limit_check = await self.check_email_send_limit(email, email_send_limit_count)
        if not email_send_limit_check:
            raise BadRequestError("该邮箱发送验证码过于频繁")
        ip_send_limit_check = await self.check_ip_send_limit(ip, ip_send_limit_count)
        if not ip_send_limit_check:
            raise BadRequestError("当前网络发送验证码过于频繁")

        # 3. 生成 6 位验证码
        verification_code = self.generate_verification_code(6)
        cache_key = f"{EMAIL_VERIFICATION_CODE_KEY_PREFIX}:{email}"
        ttl = 300
        await redis_client.setex(cache_key, ttl, verification_code)

        # 4. 后台发送邮件
        await arq_pool.enqueue_job('send_verification_email_task', email, verification_code)
    
    async def create_user(self, db: AsyncSession, user_in: user_schema.UserCreate, ip: str) -> User:
        # 1. 重复注册检查，抛出异常
        register_data = user_in.model_dump(exclude={"password", "verification_code"})
        is_registered = await self.user_repo.is_registered(db, register_data)
        if is_registered:
            raise BadRequestError("用户名/邮箱/手机号已存在")
        # 2. 验证码检查
        # 验证限流检查
        email_verify_limit_count = 5
        ip_verify_limit_count = 30
        email_verify_limit_check = await self.check_email_verify_limit(user_in.email, email_verify_limit_count)
        if not email_verify_limit_check:
            raise BadRequestError("该邮箱验证过于频繁")
        ip_verify_limit_check = await self.check_ip_verify_limit(ip, ip_verify_limit_count)
        if not ip_verify_limit_check:
            raise BadRequestError("当前网络验证过于频繁")
        # 验证码核验
        cache_key = f"{EMAIL_VERIFICATION_CODE_KEY_PREFIX}:{user_in.email}"
        verification_code_record = await redis_client.get(cache_key)
        if verification_code_record is None or verification_code_record != user_in.verification_code:
            raise BadRequestError("验证码错误")
        
        # 创建新用户
        # 密码哈希
        hashed_pw = security.hash_password(user_in.password)
        register_data["hashed_password"] = hashed_pw
        # 创建用户
        user = await self.user_repo.create_user(db, register_data)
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
    # 用户登录验证
    async def authenticate_user(self, db: AsyncSession, user_in: user_schema.UserLogin) -> User | None:
        # 依次选择数据层调用方法尝试获取用户
        user = await self.get_user(db, user_in.identifier, by="user_name")
        if user is None:
            email = user_in.identifier.lower()
            user = await self.get_user(db, email, by="email")
        # 用户不存在，抛出 ValueError
        if user is None:
            raise UnauthorizedError("用户/邮箱/密码错误")
        # 密码错误，抛出 ValueError
        if not security.verify_password(user_in.password, user.hashed_password):
            raise UnauthorizedError("用户/邮箱/密码错误")
        # 账户冻结，抛出 ValueError
        if user.status == AccountStatus.INACTIVE:
            raise UnauthorizedError("用户已冻结，请联系管理员", "Account_Disabled")
        # 账户已删除，抛出 ValueError
        if user.status == AccountStatus.DELETED:
            raise UnauthorizedError("用户不存在", "User_Not_Found")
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
        payload = security.decode_refresh_token(refresh_token)

        user_id = int(payload.get("sub"))
        if not user_id:
            raise UnauthorizedError("刷新令牌异常", "Refresh_token_Invalid")
        
        # 2. 检验合法性
        user = await self.get_user(db, user_id, by="id")
        if user is None or user.status != AccountStatus.ACTIVE:
            raise UnauthorizedError("账号不可用", "Account_Disabled")
        
        # 3. 对 refresh_token 进行 hash 并查询数据库进行验证
        token_hash = security.hash_refresh_token(refresh_token)
        record = await self.user_repo.get_refresh_token(db, token_hash)
        if record is None:
            raise UnauthorizedError("刷新令牌异常", "Refresh_token_Invalid")
        if record.expired_at < datetime.now(timezone.utc):
            raise UnauthorizedError("刷新令牌过期", "Refresh_token_Expired")
        # 检测重放攻击并处理: 撤销用户所有 refresh_token， 更新 token_version
        if record.is_revoked:
            
            await self.user_repo.revoke_all_refresh_tokens(db, user_id)
            await self.user_repo.increment_token_version(db, user_id)
            await db.commit()
            raise UnauthorizedError("刷新令牌非法", "Refresh_token_Revoked")
        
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
                # access_token 未过期时，加入 redis 黑名单
                if token_jti and exp:
                    now = int(datetime.now(timezone.utc).timestamp())
                    ttl = exp - now
                    if ttl >0:
                        await self.user_repo.blacklist_token(token_jti, ttl)
            except jwt.PyJWTError:
                pass

        # 2. 撤销 refresh_token
        if refresh_token:
            try:        
                token_hash = security.hash_refresh_token(refresh_token)
                record = await self.user_repo.get_refresh_token(db, token_hash)
                await self.user_repo.revoke_refresh_token(db, record)
                await db.commit()
            except jwt.PyJWTError:
                pass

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

    # 管理员封禁/解封用户
    async def admin_update_user_status(self, db: AsyncSession, admin: User, user_id: int, to_status: AccountStatus, detail: str, arq_pool: ArqRedis) -> User | None:
        # 检查权限
        if not self.is_admin_or_above(admin.role):
            raise PermissionError("普通用户无权限更改其它用户状态")
        user = await self.get_user(db, user_id, by="id")
        if user is None:
            raise NotFoundError("用户不存在")
        if self.is_admin_or_above(user.role):
            raise PermissionError("不能封禁/解封管理员")
        if user.status == to_status:
            raise BadRequestError("用户状态已一致，无有效操作")
        # 更新数据库
        update_data = {"status": to_status}
        update_user = await self.user_repo.update_user_info(db, user_id, None, update_data)
        await db.commit()

        # 执行 arq 任务发送通知
        action_type = "ban_account" if to_status == AccountStatus.INACTIVE else "unban_account"
        await arq_pool.enqueue_job("create_notification_task", action_type, admin.id, user_id, None, user_id, detail, f"{action_type}:{user_id}:{admin.id}")

        return update_user

    # 超级管理员授予/撤销管理员
    async def super_admin_update_user_role(self, db: AsyncSession, super_admin: User, user_id: int, role: UserRole, arq_pool: ArqRedis) -> User | None:
        # 检查权限
        if super_admin.role != UserRole.SUPER_ADMIN:
            raise PermissionError("非超级管理员无权限执行该操作")
        user = await self.get_user(db, user_id, by="id")
        if user is None:
            raise NotFoundError("用户不存在")
        if user.role == UserRole.SUPER_ADMIN:
            raise PermissionError("不能对超级管理员执行该操作")
        if user.role == role:
            raise BadRequestError("用户角色已一致，无有效操作")
        # 更新数据库
        update_data = {"role": role}
        update_user = await self.user_repo.update_user_info(db, user_id, None, update_data)
        await db.commit()

        # arq 任务入队，发送通知
        action_type = "grant_admin" if role == UserRole.ADMIN else "remove_admin"
        await arq_pool.enqueue_job(
            "create_notification_task", 
            action_type,
            super_admin.id,
            user_id,
            None,
            user_id,
            None,
            f"{action_type}:{user_id}:{super_admin.id}"
        )
        return update_user


    # 定期校准用户统计数据：发贴数
    async def recalc_users_posts_count(self, db: AsyncSession) -> None:
        await self.user_repo.recalc_users_posts_count(db)
        await db.commit()
    # 定期校准用户统计数据：收藏数
    async def recalc_users_bookmarks_count(self, db: AsyncSession) -> None:
        await self.user_repo.recalc_users_bookmarks_count(db)
        await db.commit()
    # 定期校准用户统计数据：粉丝数
    async def recalc_users_followers_count(self, db: AsyncSession) -> None:
        await self.user_repo.recalc_users_followers_count(db)
        await db.commit()
    # 定期校准用户统计数据：关注数
    async def recalc_users_followings_count(self, db: AsyncSession) -> None:
        await self.user_repo.recalc_users_followings_count(db)
        await db.commit()

    # 获取用户信息 + redis 缓存
    async def get_user_info(self, db: AsyncSession, user_id: int) -> user_schema.UserInfo | None:
        user = await self.user_repo.get_user_info(db, user_id)
        return user

    # 用户注销账号
    async def user_close_account(self, db: AsyncSession, user_id: int, arq_pool: ArqRedis) -> None:
        await self.user_repo.delete_user_association_record(db, user_id, arq_pool)
        await self.user_repo.user_close_account(db, user_id)
        await db.commit()

    # 用户注销时，批量删除用户关注/粉丝记录
    async def batch_delete_user_follow(self, db: AsyncSession, user_id: int, batch_size: int) -> None:
        await self.user_repo.batch_delete_user_followings(db, user_id, batch_size)
        await self.user_repo.batch_delete_user_followers(db, user_id, batch_size)
        await db.commit()