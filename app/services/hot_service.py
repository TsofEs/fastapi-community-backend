import math
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.post import Post, PostStatus
from app.repositories.hot_repo import HotRepository, post_id_to_member
from app.schemas.post_schema import HotPostItem, HotPostList, PostSummary
from app.exceptions import BadRequestError


def calc_heat(post, now: Optional[datetime] = None) -> float:
    """
    热度 = 加权互动量 × 时间衰减。
    - 评论 > 收藏 > 点赞 > 浏览；
    - 浏览量取 log1p，避免高曝光低互动内容霸榜；
    - 半衰期默认 72 小时。
    """
    now = now or datetime.now(timezone.utc)
    created_at = post.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)

    base = (
        settings.hot_weight_comment * (post.comments_count or 0)
        + settings.hot_weight_bookmark * (post.bookmarked_count or 0)
        + settings.hot_weight_like * (post.likes_count or 0)
        + settings.hot_weight_view * math.log1p(max(post.views_count or 0, 0))
    )
    age_hours = max((now - created_at).total_seconds() / 3600, 0)
    decay = 0.5 ** (age_hours / settings.hot_decay_half_life_hours)
    return round(base * decay, 6)


class HotService:
    def __init__(self, hot_repo: HotRepository):
        self.hot_repo = hot_repo

    # ===== 热度重算 =====
    # 批量重算指定帖子的热度，返回实际写入榜单的帖子数
    async def recalc_hot_posts(self, db: AsyncSession, post_ids: list[int]) -> int:
        if not post_ids:
            return 0

        result = await db.execute(
            select(
                Post.id,
                Post.post_status,
                Post.comments_count,
                Post.bookmarked_count,
                Post.likes_count,
                Post.views_count,
                Post.created_at,
            ).where(Post.id.in_(post_ids))
        )
        rows = result.all()
        now = datetime.now(timezone.utc)

        scores: dict[str, float] = {}
        invalid_members: list[str] = []
        for row in rows:
            member = post_id_to_member(row.id)
            if row.post_status in (PostStatus.PUBLISHED, PostStatus.LOCKED):
                heat = calc_heat(row, now)
                if heat > 0:
                    scores[member] = heat
                else:
                    invalid_members.append(member)
            else:
                # 草稿/已删除的帖子不应出现在榜单
                invalid_members.append(member)

        # 脏标记里有、但数据库已不存在的帖子，一并清出榜单
        existing_ids = {row.id for row in rows}
        invalid_members.extend(
            post_id_to_member(pid) for pid in post_ids if pid not in existing_ids
        )

        await self.hot_repo.upsert_scores(scores)
        await self.hot_repo.remove_posts(invalid_members)
        # 重算完成后删除脏标记；即使删除失败，下次重算也是幂等的
        await self.hot_repo.clear_dirty(post_ids)
        return len(scores)

    # 全量重建：分批读取所有有效帖子，覆盖 ZSET 分数（用于修正时间衰减漂移）
    async def rebuild_all_hot_posts(self, db: AsyncSession) -> int:
        last_id = 0
        total = 0
        now = datetime.now(timezone.utc)
        while True:
            result = await db.execute(
                select(
                    Post.id,
                    Post.post_status,
                    Post.comments_count,
                    Post.bookmarked_count,
                    Post.likes_count,
                    Post.views_count,
                    Post.created_at,
                )
                .where(
                    Post.id > last_id,
                    Post.post_status.in_([PostStatus.PUBLISHED, PostStatus.LOCKED]),
                )
                .order_by(Post.id.asc())
                .limit(settings.hot_rebuild_batch_size)
            )
            batch = result.all()
            if not batch:
                break

            scores: dict[str, float] = {}
            for row in batch:
                heat = calc_heat(row, now)
                if heat > 0:
                    scores[post_id_to_member(row.id)] = heat

            await self.hot_repo.upsert_scores(scores)
            last_id = batch[-1].id
            total += len(scores)

            if len(batch) < settings.hot_rebuild_batch_size:
                break
        return total

    # ===== 游标分页查询 =====
    @staticmethod
    def _encode_cursor(score: float, member: str) -> str:
        return f"{score}:{member}"

    @staticmethod
    def _decode_cursor(cursor: str) -> tuple[float, str]:
        try:
            score_str, member = cursor.rsplit(":", 1)
            return float(score_str), member
        except (ValueError, AttributeError):
            raise BadRequestError("cursor 参数非法")

    async def get_hot_posts(self, db: AsyncSession, cursor: Optional[str], limit: int) -> HotPostList:
        # 1. 解析游标
        limit = min(limit, settings.hot_page_max_limit)
        cursor_score: Optional[float] = None
        cursor_member: Optional[str] = None
        if cursor:
            cursor_score, cursor_member = self._decode_cursor(cursor)

        # 2. 多取 1 条用于判断 has_more
        want = limit + 1
        max_score = cursor_score if cursor_score is not None else "+inf"
        items: list[tuple[int, float]] = []
        offset = 0
        batch = want
        while len(items) < want:
            rows = await self.hot_repo.get_hot_page(max_score, "-inf", offset, batch)
            if not rows:
                break
            for member, score in rows:
                # 同一分数的成员按倒序返回；跳过上一页已经返回过的同分项
                if (
                    cursor_score is not None
                    and abs(score - cursor_score) < 1e-9
                    and member >= cursor_member
                ):
                    continue
                items.append((int(member), score))
                if len(items) == want:
                    break
            offset += len(rows)
            if len(rows) < batch:
                break

        has_more = len(items) > limit
        page_items = items[:limit]

        # 3. 组装响应
        next_cursor = None
        if has_more and page_items:
            last_id, last_score = page_items[-1]
            next_cursor = self._encode_cursor(last_score, post_id_to_member(last_id))

        rows = await self.hot_repo.get_post_summaries(db, [pid for pid, _ in page_items])
        summary_map = {row["id"]: PostSummary.model_validate(dict(row)) for row in rows}

        posts: list[HotPostItem] = []
        missing_members: list[str] = []
        for post_id, score in page_items:
            summary = summary_map.get(post_id)
            if summary is None:
                # 帖子已删除/状态变更但仍在榜单，惰性清理
                missing_members.append(post_id_to_member(post_id))
                continue
            posts.append(HotPostItem(**summary.model_dump(), heat_score=score))

        if missing_members:
            await self.hot_repo.remove_posts(missing_members)

        return HotPostList(posts=posts, next_cursor=next_cursor, has_more=has_more)