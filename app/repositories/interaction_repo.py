import json
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, update, delete, and_, or_, union_all
from sqlalchemy.orm import selectinload
from datetime import datetime

from app.core.redis_client import redis_client
from app.models.user import User, AccountStatus
from app.models.comment import Comment, CommentStatus
from app.models.post import Post, PostStatus
from app.models.association import post_like, comment_like, user_bookmark, user_follows
from app.schemas.user_schema import UserInfo
from app.repositories.post_repo import POST_KEY_PREFIX

POST_LIKED_USER_KEY_PREFIX = "post_liked_user:"
#POST_LIKE_COUNT_KEY_PREFIX = "post_like_count:"
COMMENT_LIKE_KEY_PREFIX = "comment_like_user:"

LIKE_POST_LUA_SCRIPT = """
local is_liked = redis.call('SISMEMBER', KEYS[1], ARGV[1])
local post_cache_exists = redis.call('EXISTS', KEYS[2])
if is_liked == 1 then
    redis.call('SREM', KEYS[1], ARGV[1])
    if post_cache_exists == 1 then
        redis.call('HINCRBY', KEYS[2], 'likes_count', -1)
    end
    return 0
else
    redis.call('SADD', KEYS[1], ARGV[1])
    if post_cache_exists == 1 then
        redis.call('HINCRBY', KEYS[2], 'likes_count', 1)
    end
    return 1
end
"""

class InteractionRepository:
    # 查询文章点赞状态
    async def post_is_liked(self, db: AsyncSession, post_id: int, user_id: int) -> bool:
        cache_key = f"{POST_LIKED_USER_KEY_PREFIX}:{post_id}" 
        # 若该文章点赞集合存在缓存Set，直接返回结果
        if await redis_client.exists(cache_key) > 0:
            print("查询文章点赞缓存命中")
            return await redis_client.sismember(cache_key, user_id) == 1
        # 缓存不存在，则查询数据库
        print("查询文章点赞缓存未命中")
        stmt = select(post_like.c.user_id).where(post_like.c.post_id == post_id)
        result = await db.execute(stmt)
        user_ids = result.scalars().all()
        # 若数据库无记录，创建短期空缓存防止缓存穿透；否则按查询结果创建缓存
        if not user_ids:
            await redis_client.sadd(cache_key, "__EMPTY__")
            await redis_client.expire(cache_key, 60)
            return False
        await redis_client.sadd(cache_key, *user_ids)
        return user_id in user_ids

    # 获取文章点赞数/暂弃用
    async def get_post_like_count(self, db: AsyncSession, post_id: int) -> int:
        post_like_count_key = f"{POST_KEY_PREFIX}:{post_id}"
        # 若该文章点赞数有缓存，直接返回结果
        cached_like_count = await redis_client.hget(post_like_count_key, "likes_count")
        if cached_like_count is not None:
            return int(cached_like_count)

    # 切换点赞状态
    async def toggle_post_like(self, db: AsyncSession, post_id: int, user_id: int):
        post_liked_user_key = f"{POST_LIKED_USER_KEY_PREFIX}:{post_id}"
        post_key = f"{POST_KEY_PREFIX}:{post_id}"
        # 执行 Lua 脚本
        likes_count = await redis_client.hget(post_key, "likes_count")
        print(f"likes_count: {likes_count},type: {type(likes_count)}")
        result = await redis_client.eval(LIKE_POST_LUA_SCRIPT, 2, post_liked_user_key, post_key, user_id)
        print(f"执行点赞文章 Lua 脚本后: {result}")
        # 发送消息到 Stream
        message = {
            "post_id": post_id,
            "user_id": user_id,
            "action": "like" if result == 1 else "unlike"
        }
        await redis_client.xadd("post_likes", message, maxlen=10000)
        return result

    # 更新文章点赞数据库状态
    async def update_db_post_like(self, db: AsyncSession, post_id: int, user_id: int, action: str):
        stmt = select(post_like).where(and_(post_like.c.post_id == post_id, post_like.c.user_id == user_id))
        result = await db.execute(stmt)
        exists = result.first() is not None
        if action == "like":
            if exists:
                return action == "like"
            await db.execute(post_like.insert().values(post_id=post_id, user_id=user_id))
            await db.execute(update(Post).where(Post.id == post_id).values(likes_count=Post.likes_count + 1))
        elif action == "unlike":
            if not exists:
                return action == "like"
            await db.execute(post_like.delete().where(and_(post_like.c.post_id == post_id, post_like.c.user_id == user_id)))
            await db.execute(update(Post).where(Post.id == post_id).values(likes_count=Post.likes_count - 1))
        await db.flush()

        return action == "like"

    # 查询评论点赞状态
    async def comment_is_liked(self, db: AsyncSession, comment_id: int, user_id: int) -> bool:
        stmt = select(comment_like).where(and_(comment_like.c.comment_id == comment_id, comment_like.c.user_id == user_id))
        result = await db.execute(stmt)
        return True if result.first() else False

    # 点赞评论
    async def like_comment(self, db: AsyncSession, comment_id: int, user_id: int):
        await db.execute(comment_like.insert().values(comment_id=comment_id, user_id=user_id))
        await db.execute(update(Comment).where(Comment.id == comment_id).values(likes_count=Comment.likes_count + 1))
        await db.flush()
        return True

    # 取消点赞评论
    async def cancel_like_comment(self, db: AsyncSession, comment_id: int, user_id: int):
        await db.execute(comment_like.delete().where(and_(comment_like.c.comment_id == comment_id, comment_like.c.user_id == user_id)))
        await db.execute(update(Comment).where(Comment.id == comment_id).values(likes_count=Comment.likes_count - 1))
        await db.flush()
        return False

    # 查询用户是否收藏文章
    async def is_bookmarked(self, db: AsyncSession, post_id: int, user_id: int) -> bool:
        stmt = select(user_bookmark).where(and_(user_bookmark.c.post_id == post_id, user_bookmark.c.user_id == user_id))
        result = await db.execute(stmt)
        return True if result.first() else False

    # 收藏文章
    async def bookmark_post(self, db: AsyncSession, post_id: int, user_id: int):
        await db.execute(user_bookmark.insert().values(post_id=post_id, user_id=user_id))
        await db.flush()
        return True
    # 用户收藏数+1
    async def increase_bookmarks_count(self, db: AsyncSession, user_id: int, post_id: int):
        await db.execute(update(User).where(User.id == user_id).values(bookmarks_count=User.bookmarks_count + 1))
        await db.execute(update(Post).where(Post.id == post_id).values(bookmarked_count=Post.bookmarked_count + 1))
        await db.flush()
        

    # 取消收藏文章
    async def cancel_bookmark_post(self, db: AsyncSession, post_id: int, user_id: int):
        await db.execute(user_bookmark.delete().where(and_(user_bookmark.c.post_id == post_id, user_bookmark.c.user_id == user_id)))
        await db.flush()
        return False
    # 用户收藏数-1
    async def decrease_bookmarks_count(self, db: AsyncSession, user_id: int, post_id: int):
        await db.execute(update(User).where(User.id == user_id).values(bookmarks_count=User.bookmarks_count - 1))
        await db.execute(update(Post).where(Post.id == post_id).values(bookmarked_count=Post.bookmarked_count - 1))
        await db.flush()

    # 查询用户是否关注
    async def is_followed(self, db: AsyncSession, follower_id: int, following_id: int) -> bool:
        stmt = select(user_follows).where(and_(user_follows.c.follower_id == follower_id, user_follows.c.following_id == following_id))
        result = await db.execute(stmt)
        return True if result.first() else False

    # 关注用户
    async def follow_user(self, db: AsyncSession, follower_id: int, following_id: int):
        await db.execute(user_follows.insert().values(follower_id=follower_id, following_id=following_id))
        await db.execute(update(User).where(User.id == follower_id).values(followings_count=User.followings_count + 1))
        await db.execute(update(User).where(User.id == following_id).values(followers_count=User.followers_count + 1))
        await db.flush()
        # 删除关注及粉丝列表第一页缓存
        await redis_client.delete(f"following_list:{follower_id}")
        await redis_client.delete(f"follower_list:{following_id}")
        return True

    # 取消关注用户
    async def cancel_follow_user(self, db: AsyncSession, follower_id: int, following_id: int):
        await db.execute(user_follows.delete().where(and_(user_follows.c.follower_id == follower_id, user_follows.c.following_id == following_id)))
        await db.execute(update(User).where(User.id == follower_id).values(followings_count=User.followings_count - 1))
        await db.execute(update(User).where(User.id == following_id).values(followers_count=User.followers_count - 1))
        await db.flush()
        # 删除关注及粉丝列表第一页缓存
        await redis_client.delete(f"following_list:{follower_id}")
        await redis_client.delete(f"follower_list:{following_id}")
        return False

    # 检查文章状态正常
    async def check_post_status(self, db: AsyncSession, post_id: int):
        post = await db.get(Post, post_id)
        if post is None or post.post_status == PostStatus.DELETED:
            return None
        return True if post.post_status == PostStatus.PUBLISHED else False
    # 检查用户状态正常
    async def check_user_status(self, db: AsyncSession, user_id: int):
        user = await db.get(User, user_id)
        if user is None or user.status == AccountStatus.DELETED:
            return None
        return True if user.status == AccountStatus.ACTIVE else False
    # 检查评论状态正常
    async def check_comment_status(self, db: AsyncSession, comment_id: int):
        comment = await db.get(Comment, comment_id)
        if comment is None or comment.comment_status != CommentStatus.PUBLISHED:
            return None
        check_post_status = await db.scalar(select(Post.post_status).where(Post.id == comment.post_id))
        if check_post_status != PostStatus.PUBLISHED:
            return False
        return True if comment.comment_status == CommentStatus.PUBLISHED else False

    # 定时更新文章、评论交互状态
    async def refresh_post_status(self, db: AsyncSession, post_id: int):
        likes_count = await db.scalar(select(func.count()).where(post_like.c.post_id == post_id))
        bookmarked_count = await db.scalar(select(func.count()).where(user_bookmark.c.post_id == post_id))
        comments_count = await db.scalar(select(func.count()).where(Comment.post_id == post_id))
        await db.execute(
            update(Post)
            .where(Post.id == post_id)
            .values(
                likes_count=likes_count,
                bookmarked_count=bookmarked_count,
                comments_count=comments_count
            )
        )
        await db.flush()
    async def refresh_comment_status(self, db: AsyncSession, comment_id: int):
        likes_count = await db.scalar(select(func.count()).where(comment_like.c.comment_id == comment_id))
        await db.execute(
            update(Comment)
            .where(Comment.id == comment_id)
            .values(
                likes_count=likes_count
            )
        )

    # 获取关注列表
    async def get_following_list(self, db: AsyncSession, user_id: int, skip: int = 0, limit: int = 20):
        stmt = (
            select(User)
            .join(user_follows, user_follows.c.following_id == User.id)
            .where(user_follows.c.follower_id == user_id, User.status.in_([AccountStatus.ACTIVE, AccountStatus.INACTIVE]))
        )
        total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
        result = await db.execute(stmt.offset(skip).limit(limit))
        return result.scalars().all(), total
    # redis获取关注列表第一页
    async def get_following_list_cached(self, db: AsyncSession, user_id: int):
        key = f"following_list:{user_id}"
        cached = await redis_client.get(key)
        if cached is not None:
            await redis_client.expire(key, 300)
            data = json.loads(cached)
            return data["items"], data["total"]
        following_list, total = await self.get_following_list(db, user_id, 0, 20)
        items = [UserInfo.model_validate(item).model_dump() for item in following_list]
        data = {"items": items, "total": total}
        await redis_client.setex(key, 300, json.dumps(data))
        return items, total

    # 获取粉丝列表
    async def get_follower_list(self, db: AsyncSession, user_id: int, skip: int = 0, limit: int = 20):
        stmt = (
            select(User)
            .join(user_follows, user_follows.c.follower_id == User.id)
            .where(user_follows.c.following_id == user_id, User.status.in_([AccountStatus.ACTIVE, AccountStatus.INACTIVE]))
        )
        total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
        result = await db.execute(stmt.offset(skip).limit(limit))
        return result.scalars().all(), total

    # redis获取粉丝列表第一页
    async def get_follower_list_cached(self, db: AsyncSession, user_id: int):
        key = f"follower_list:{user_id}"
        cached = await redis_client.get(key)
        if cached is not None:
            await redis_client.expire(key, 300)
            data = json.loads(cached)
            return data["items"], data["total"]
        follower_list, total = await self.get_follower_list(db, user_id, 0, 20)
        items = [UserInfo.model_validate(item).model_dump() for item in follower_list]
        data = {"items": items, "total": total}
        await redis_client.setex(key, 300, json.dumps(data))
        return items, total
