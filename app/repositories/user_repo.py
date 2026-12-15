import json
import asyncio
import time
from sqlalchemy import select, update, or_, func, delete
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional
from datetime import datetime, timedelta, timezone
from qcloud_cos import CosS3Client
from arq import ArqRedis

from app.models.user import User, AccountStatus
from app.models.refresh_token import RefreshToken
from app.models.post import Post, PostStatus
from app.models.comment import Comment
from app.core import config
from app.core.redis_client import redis_client
from app.models.association import user_bookmark, user_follows, post_like, comment_like
from app.schemas.user_schema import UserInfo

BLACKLIST_KEY_PREFIX = "blacklist"

users = User.__table__
posts = Post.__table__
comments = Comment.__table__

class UserRepository:
    # 重复注册检查:用户名、邮箱、手机号
    async def is_registered(self, db: AsyncSession, register_data: dict) -> bool:
        # 只检查非空字段，判断各字段非空时分别添加查询条件
        conditions = []
        if register_data.get("user_name") and register_data["user_name"]:
            conditions.append(User.user_name == register_data["user_name"])
        if register_data.get("email") and register_data["email"]:
            conditions.append(User.email == register_data["email"])
        if register_data.get("mobile_number") and register_data["mobile_number"] != "":    # 避免空字符串
            conditions.append(User.mobile_number == register_data["mobile_number"])
        if not conditions:
            return False
        
        # 执行查询
        existing = await db.execute(select(User).where(or_(*conditions)))
        return existing.first() is not None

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
    async def create_user(self, db: AsyncSession, register_data: dict) -> User:
        user = User(**register_data)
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

    # 加入 token 黑名单
    async def blacklist_token(self, token_jti: str, ttl: int) -> None:
        blacklist_key = f"{BLACKLIST_KEY_PREFIX}: {token_jti}"
        await redis_client.setex(blacklist_key, ttl, "1")

    # 检查 token 版本
    async def check_token_version(self, db: AsyncSession, user_id: int, token_version: int) -> bool:
        result = await db.execute(
            select(User.token_version)
            .where(User.id == user_id)
        )
        return result.scalar_one_or_none() == token_version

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



    # 定期校准用户发帖数
    async def recalc_users_posts_count(self, db: AsyncSession) -> None:
        # 1. 子查询：按作者ID分组查询每个作者发布的帖子数量
        count_subq = (
            select(
                posts.c.author_id,
                func.count().label("cnt")
            )
            .where(posts.c.post_status.in_([PostStatus.PUBLISHED, PostStatus.LOCKED]))
            .group_by(posts.c.author_id)
            .subquery()
        )

        # 2. 构建一个包含所有用户帖子数的查询，没有帖子的用户帖子数设置为0
        user_count_subq = (
            select(
                users.c.id,
                func.coalesce(count_subq.c.cnt, 0).label("cnt")
            )
            .outerjoin(count_subq, users.c.id == count_subq.c.author_id)
            .subquery()
        )

        # 3. 更新用户表中post_count与 user_count_subq 查询中不一致的记录
        stmt = (
            update(users)
            .values(posts_count=user_count_subq.c.cnt)
            .where(
                users.c.id == user_count_subq.c.id,
                users.c.status != AccountStatus.DELETED,
                users.c.posts_count != user_count_subq.c.cnt
            )
        )
        await db.execute(stmt)
        await db.flush()
    # 定期校准用户收藏数
    async def recalc_users_bookmarks_count(self, db: AsyncSession) -> None:
        # 1. 子查询：按用户ID分组查询每个用户收藏的有效帖子数量
        count_subq = (
            select(
                user_bookmark.c.user_id,
                func.count().label("cnt")
            )
            .join(posts, user_bookmark.c.post_id == posts.c.id)
            .where(posts.c.post_status.in_([PostStatus.PUBLISHED, PostStatus.LOCKED]))
            .group_by(user_bookmark.c.user_id)
            .subquery()
        )

        # 2. 构建一个包含所有用户收藏数的查询，没有收藏的用户收藏数设置为0
        user_count_subq = (
            select(
                users.c.id,
                func.coalesce(count_subq.c.cnt, 0).label("cnt")
            )
            .outerjoin(count_subq, users.c.id == count_subq.c.user_id)
            .subquery()
        )

        # 3. 更新用户表中bookmarks_count与 user_count_subq 查询中不一致的记录
        stmt = (
            update(users)
            .values(bookmarks_count=user_count_subq.c.cnt)
            .where(
                users.c.id == user_count_subq.c.id,
                users.c.status != AccountStatus.DELETED,
                users.c.bookmarks_count != user_count_subq.c.cnt
            )
        )
        await db.execute(stmt)
        await db.flush()
    # 定期校准用户粉丝数
    async def recalc_users_followers_count(self, db: AsyncSession) -> None:
        # 1. 子查询：按用户ID分组查询每个用户的粉丝数量
        count_subq = (
            select(
                user_follows.c.following_id,
                func.count().label("cnt")
            )
            .group_by(user_follows.c.following_id)
            .subquery()
        )

        # 2. 构建一个包含所有用户粉丝数的查询，没有粉丝的用户粉丝数设置为0
        user_count_subq = (
            select(
                users.c.id,
                func.coalesce(count_subq.c.cnt, 0).label("cnt")
            )
            .outerjoin(count_subq, users.c.id == count_subq.c.following_id)
            .subquery()
        )

        # 3. 更新用户表中followers_count与 user_count_subq 查询中不一致的记录
        stmt = (
            update(users)
            .values(followers_count=user_count_subq.c.cnt)
            .where(
                users.c.id == user_count_subq.c.id,
                users.c.status != AccountStatus.DELETED,
                users.c.followers_count != user_count_subq.c.cnt
            )
        )
        await db.execute(stmt)
        await db.flush()
    # 定期校准用户关注数
    async def recalc_users_followings_count(self, db: AsyncSession) -> None:
        # 1. 子查询：按用户ID分组查询每个用户的关注数量
        count_subq = (
            select(
                user_follows.c.follower_id,
                func.count().label("cnt")
            )
            .group_by(user_follows.c.follower_id)
            .subquery()
        )
        # 2. 构建一个包含所有用户关注数的查询，没有关注的用户关注数设置为0
        user_count_subq = (
            select(
                users.c.id,
                func.coalesce(count_subq.c.cnt, 0).label("cnt")
            )
            .outerjoin(count_subq, users.c.id == count_subq.c.follower_id)
            .subquery()
        )
        # 3. 更新用户表中followings_count与 user_count_subq 查询中不一致的记录
        stmt = (
            update(users)
            .values(followings_count=user_count_subq.c.cnt)
            .where(
                users.c.id == user_count_subq.c.id,
                users.c.status != AccountStatus.DELETED,
                users.c.followings_count != user_count_subq.c.cnt
            )
        )
        await db.execute(stmt)
        await db.flush()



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
    async def get_user_info(self, db: AsyncSession, user_id: int):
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

    async def delete_user_association_record(self, db: AsyncSession, user_id: int, arq_pool: ArqRedis):
        # 删除该用户收藏中间表记录，关注/粉丝中间表记录，点赞文章、评论中间表记录
        # 删除该用户收藏中间表记录，相关文章收藏数 -1
        bookmarks_list = await db.execute(delete(user_bookmark).where(user_bookmark.c.user_id == user_id).returning(user_bookmark.c.post_id))
        bookmark_posts_ids = bookmarks_list.scalars().all()
        if bookmark_posts_ids:
            await db.execute(update(posts).where(posts.c.id.in_(bookmark_posts_ids)).values(bookmarked_count=posts.c.bookmarked_count - 1))
        # 删除该用户点赞文章中间表记录，相关文章点赞数 -1
        posts_like_list = await db.execute(delete(post_like).where(post_like.c.user_id == user_id).returning(post_like.c.post_id))
        like_posts_ids = posts_like_list.scalars().all()
        if like_posts_ids:
            await db.execute(update(posts).where(posts.c.id.in_(like_posts_ids)).values(likes_count=posts.c.likes_count - 1))
        # 删除该用户点赞评论中间表记录，相关评论点赞数 -1
        comments_like_list = await db.execute(delete(comment_like).where(comment_like.c.user_id == user_id).returning(comment_like.c.comment_id))
        like_comments_ids = comments_like_list.scalars().all()
        if like_comments_ids:
            await db.execute(update(comments).where(comments.c.id.in_(like_comments_ids)).values(likes_count=comments.c.likes_count - 1))

        await db.flush()
        # 删除该用户关注/粉丝中间表记录，相关用户粉丝数/关注数 -1：因操作量可能较大，采用 ARQ 异步任务处理
        await arq_pool.enqueue_job('batch_delete_user_follow_task', user_id, batch_size=1000)


    async def batch_delete_user_followings(self, db: AsyncSession, user_id: int, batch_size: int = 1000):
        # 分批删除用户关注中间表记录，相关用户粉丝数 -1
        total_deleted = 0
        while True:
            try:
                # 构建子查询，查询该用户关注ID
                following_subquery = (
                    select(user_follows.c.following_id)
                    .where(user_follows.c.follower_id == user_id)
                    .limit(batch_size)
                )
                # 基于子查询批量删除中间表记录，相关用户粉丝数 -1
                association_stmt = (
                    delete(user_follows)
                    .where(
                        user_follows.c.following_id.in_(following_subquery),
                        user_follows.c.follower_id == user_id
                    )
                )
                stmt = (
                    update(users)
                    .where(users.c.id.in_(following_subquery))
                    .values(followers_count=users.c.followers_count - 1)
                )
                await db.execute(stmt)
                result = await db.execute(association_stmt)
                await db.commit()
                deleted_rows = result.rowcount
                total_deleted += deleted_rows
                # 如果本次删除的行数小于 batch_size，则表示已经删除完毕
                if deleted_rows < batch_size:
                    break
                # 每次删除后，短暂停顿，减少数据库压力
                await asyncio.sleep(0.1)
            except Exception as e:
                await db.rollback()
                print(f"用户注销后分批删除用户关注数据失败: {e}")
                break

    async def batch_delete_user_followers(self, db: AsyncSession, user_id: int, batch_size: int = 1000):
        # 分批删除用户粉丝中间表记录，相关用户关注数 -1
        total_deleted = 0
        while True:
            try:
                # 构建子查询，查询该用户粉丝ID
                follower_subquery = (
                    select(user_follows.c.follower_id)
                    .where(user_follows.c.following_id == user_id)
                    .limit(batch_size)
                )
                # 基于子查询批量删除中间表记录，相关用户关注数 -1
                association_stmt = (
                    delete(user_follows)
                    .where(
                        user_follows.c.follower_id.in_(follower_subquery),
                        user_follows.c.following_id == user_id
                    )
                )
                stmt = (
                    update(User)
                    .where(User.id.in_(follower_subquery))
                    .values(followings_count=User.followings_count - 1)
                )
                await db.execute(stmt)
                result = await db.execute(association_stmt)
                await db.commit()
                deleted_rows = result.rowcount
                total_deleted += deleted_rows
                # 如果本次删除的行数小于 batch_size，则表示已经删除完毕
                if deleted_rows < batch_size:
                    break
                # 每次删除后，短暂停顿，减少数据库压力
                await asyncio.sleep(0.1)
            except Exception as e:
                await db.rollback()
                print(f"用户注销后分批删除用户粉丝数据失败: {e}")
                break