from typing import Optional
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.redis_client import redis_client
from app.models.post import Post, PostStatus
from app.models.user import User
from app.models.tag import Tag
from app.models.association import post_tag

HOT_MEMBER_WIDTH = 20  # 成员零填充宽度，保证同分时按 post_id 字典序排序


def post_id_to_member(post_id: int) -> str:
    """帖子 ID 转 ZSET 成员：零填充，保证字典序与数字序一致"""
    return f"{post_id:0{HOT_MEMBER_WIDTH}d}"


class HotRepository:
    """热门贴数据层：只负责 Redis / DB 读写，不包含热度公式"""

    # 渐进式扫描待重算的帖子 ID，返回新的 scan 游标与 ID 列表
    async def scan_dirty_post_ids(self, cursor: int = 0, count: Optional[int] = None) -> tuple[int, list[int]]:
        cursor, keys = await redis_client.scan(
            cursor=cursor,
            match=f"{settings.hot_dirty_prefix}*",
            count=count or settings.hot_scan_batch,
        )
        post_ids: list[int] = []
        for key in keys:
            try:
                post_ids.append(int(key.rsplit(":", 1)[1]))
            except (IndexError, ValueError):
                # 非法 Key 直接跳过，避免脏数据打断整批重算
                continue
        return cursor, post_ids

    # 批量写入/更新热度分
    async def upsert_scores(self, scores: dict[str, float]) -> None:
        if scores:
            await redis_client.zadd(settings.hot_zset_key, scores)

    # 从排行榜移除帖子
    async def remove_posts(self, members: list[str]) -> None:
        if members:
            await redis_client.zrem(settings.hot_zset_key, *members)

    # 清除脏标记
    async def clear_dirty(self, post_ids: list[int]) -> None:
        if post_ids:
            keys = [f"{settings.hot_dirty_prefix}{pid}" for pid in post_ids]
            await redis_client.delete(*keys)

    # 按分数区间倒序读取（游标分页）
    async def get_hot_page(self, max_score, min_score, offset: int, count: int) -> list[tuple[str, float]]:
        return await redis_client.zrevrangebyscore(
            settings.hot_zset_key,
            max_score,
            min_score,
            start=offset,
            num=count,
            withscores=True,
        )

    # 当前榜单容量（用于判断是否需要冷启动重建）
    async def get_hot_size(self) -> int:
        return await redis_client.zcard(settings.hot_zset_key)

    # 按 ID 批量读取文章摘要（顺序由调用方按热度维护）
    async def get_post_summaries(self, db: AsyncSession, post_ids: list[int]):
        if not post_ids:
            return []
        # 标签聚合子查询
        tag_subq = (
            select(post_tag.c.post_id, func.array_agg(Tag.name).label("tags"))
            .join(Tag, Tag.id == post_tag.c.tag_id)
            .group_by(post_tag.c.post_id)
            .subquery()
        )
        stmt = (
            select(
                Post.id,
                Post.title,
                User.user_name.label("author_name"),
                Post.post_status,
                Post.post_section,
                Post.is_pinned,
                Post.is_essence,
                Post.views_count,
                tag_subq.c.tags,
                Post.likes_count,
                Post.comments_count,
                Post.created_at,
                Post.updated_at,
                Post.last_comment_time,
            )
            .join(User, User.id == Post.author_id)
            .outerjoin(tag_subq, tag_subq.c.post_id == Post.id)
            .where(
                Post.id.in_(post_ids),
                Post.post_status.in_([PostStatus.PUBLISHED, PostStatus.LOCKED]),
            )
        )
        result = await db.execute(stmt)
        return result.mappings().all()