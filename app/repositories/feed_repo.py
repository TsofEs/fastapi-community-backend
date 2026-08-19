from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func

from app.core.redis_client import redis_client
from app.models.association import user_follows, post_tag
from app.models.user import User, AccountStatus
from app.models.post import Post, PostSection, PostStatus
from app.models.tag import Tag
from app.core.config import settings

class FeedRepository:
    async def push_to_feed(self, db: AsyncSession, post_id: int, author_id: int, timestamp: int) -> None:
        stmt = (
            select(user_follows.c.follower_id)
            .join(User, User.id == user_follows.c.follower_id)
            .where(user_follows.c.following_id == author_id, User.status.in_([AccountStatus.ACTIVE, AccountStatus.INACTIVE]))
        )
        result = await db.execute(stmt)
        follower_ids = result.scalars().all()
        pipeline = redis_client.pipeline()
        for follower_id in follower_ids:
            key = f"feed:{follower_id}"
            pipeline.zadd(key, {post_id: timestamp})
            pipeline.zremrangebyrank(key, 0, -settings.feed_max_length-1)
        await pipeline.execute()

    async def get_user_feed(self, db: AsyncSession, user_id: int) -> list[tuple] | None:
        key = f"feed:{user_id}"
        post_ids = await redis_client.zrevrange(key, 0, settings.feed_max_length-1, withscores=True)
        return post_ids

    async def get_user_followers_count(self, db: AsyncSession, user_id: int) -> int:
        stmt = select(User.followers_count).where(User.id == user_id)
        result = await db.execute(stmt)
        return result.scalar_one_or_none()

    async def get_big_v_ids(self, db: AsyncSession, user_id: int) -> list[int] | None:
        stmt = (select(
            user_follows.c.following_id
        ).join(User, User.id == user_follows.c.following_id)
        .where(
            user_follows.c.follower_id == user_id, 
            User.status.in_([AccountStatus.ACTIVE, AccountStatus.INACTIVE]), 
            User.followers_count >= settings.feed_push_threshold
        ))
        result = await db.execute(stmt)
        return result.scalars().all()
    
    async def add_to_post_pool(self, db: AsyncSession, post_id: int, author_id: int, timestamp: int):
        key = f"big_v_post:{author_id}"
        await redis_client.zadd(key, {post_id: timestamp})

    async def pull_from_post_pool(self, db: AsyncSession, author_id: int) -> list[tuple] | None:
        key = f"big_v_post:{author_id}"
        post_ids = await redis_client.zrevrange(key, 0, 9, withscores=True)
        return post_ids

    async def get_feed_posts(self, db: AsyncSession, post_ids: list[int]):
        # 标签子查询
        tag_subq = (
            select(
            post_tag.c.post_id,
            func.array_agg(Tag.name).label("tags")
            ).join(Tag, Tag.id == post_tag.c.tag_id)
            .group_by(post_tag.c.post_id)
            .subquery()
        )
        stmt = (
            select(
                Post.id,
                Post.title,
                func.left(Post.content, 200).label("summary"),
                User.user_name.label("author"),
                Post.post_status,
                Post.post_section,
                tag_subq.c.tags,
                Post.likes_count,
                Post.comments_count,
                Post.created_at,
                Post.updated_at,
                Post.last_comment_time
            ).join(User, User.id == Post.author_id)
            .outerjoin(tag_subq, tag_subq.c.post_id == Post.id)
            .where(
                Post.id.in_(post_ids),
                Post.post_status.in_([PostStatus.PUBLISHED, PostStatus.LOCKED])
            ).order_by(Post.created_at.desc())
        )
        result = await db.execute(stmt)
        return result.mappings().all()