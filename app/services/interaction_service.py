from sqlalchemy.ext.asyncio import AsyncSession
from typing import Literal
from arq import ArqRedis

from app.repositories.interaction_repo import InteractionRepository
from app.schemas.user_schema import UserInfo
from app.schemas.interaction_schema import PostInteraction
from app.exceptions import NotFoundError, BadRequestError
from app.utils.redis_utils import mark_post_hot_dirty

class InteractionService:
    # 初始化
    def __init__ (self, interaction_repo: InteractionRepository):
        self.interaction_repo = interaction_repo

    # 显示文章交互状态
    async def get_post_interaction_status(self, db: AsyncSession, post_id: int, user_id: int):
        if user_id is None:
            return PostInteraction(
                is_bookmarked=False,
                is_liked=False
            )
        is_liked = await self.interaction_repo.post_is_liked(db, post_id, user_id)
        is_bookmarked = await self.interaction_repo.is_bookmarked(db, post_id, user_id)
        return PostInteraction(
            is_bookmarked=is_bookmarked,
            is_liked=is_liked
        )

    # 点赞
    async def toggle_like(self, db: AsyncSession, target_type: Literal["post", "comment"], target_id: int, author_id: int, user_id: int, arq_pool: ArqRedis) -> bool:
        if target_type == "post":
            is_post_status_ok = await self.interaction_repo.check_post_status(db, target_id)
            if is_post_status_ok is None:
                raise NotFoundError("文章不存在")
            if not is_post_status_ok:
                raise BadRequestError("无法点赞该文章")
            result = await self.interaction_repo.toggle_post_like(db, target_id, user_id)
        elif target_type == "comment":
            is_comment_status_ok = await self.interaction_repo.check_comment_status(db, target_id)
            if is_comment_status_ok is None:
                raise NotFoundError("评论不存在")
            if not is_comment_status_ok:
                raise BadRequestError("无法点赞该评论")
            is_liked = await self.interaction_repo.comment_is_liked(db, target_id, user_id)
            if is_liked:
                result = await self.interaction_repo.cancel_like_comment(db, target_id, user_id)
            else:
                result = await self.interaction_repo.like_comment(db, target_id, user_id)
        await db.commit()

        # 文章点赞/取消点赞会改变热度，标记待重算（评论点赞不影响）
        if target_type == "post":
            await mark_post_hot_dirty(target_id)

        # 点赞通知 arq 任务
        if result:
            action_type = "post_like" if target_type == "post" else "comment_like"
            unique_key = f"{action_type}:{target_id}:{user_id}"
            await arq_pool.enqueue_job("create_notification_task", action_type, user_id, author_id, None, target_id, None, unique_key)
        return result
        
    # 更新文章点赞数据库状态
    async def update_db_post_like(self, db: AsyncSession, post_id: int, user_id: int, action: str) -> bool:
        result = await self.interaction_repo.update_db_post_like(db, post_id, user_id, action)
        await db.commit()
        return result

    # 收藏
    async def toggle_bookmark(self, db: AsyncSession, post_id: int, user_id: int) -> bool:
        is_post_status_ok = await self.interaction_repo.check_post_status(db, post_id)
        if is_post_status_ok is None:
            raise NotFoundError("文章不存在")
        if not is_post_status_ok:
            raise BadRequestError("无法收藏该文章")
        is_bookmarked = await self.interaction_repo.is_bookmarked(db, post_id, user_id)
        if is_bookmarked:
            result = await self.interaction_repo.cancel_bookmark_post(db, post_id, user_id)
            await self.interaction_repo.decrease_bookmarks_count(db, user_id, post_id)
        else:
            result = await self.interaction_repo.bookmark_post(db, post_id, user_id)
            await self.interaction_repo.increase_bookmarks_count(db, user_id, post_id)
        await db.commit()

        # 收藏/取消收藏会改变热度，标记待重算
        await mark_post_hot_dirty(post_id)
        return result

    # 关注
    async def toggle_follow(self, db: AsyncSession, follower_id: int, following_id: int, arq_pool: ArqRedis) -> bool:
        if follower_id == following_id:
            raise BadRequestError("无法关注自己")
        is_user_status_ok = await self.interaction_repo.check_user_status(db, following_id)
        if is_user_status_ok is None:
            raise NotFoundError("用户不存在")
        if not is_user_status_ok:
            raise BadRequestError("无法关注该用户")
        is_followed = await self.interaction_repo.is_followed(db, follower_id, following_id)
        if is_followed:
            result = await self.interaction_repo.cancel_follow_user(db, follower_id, following_id)
        else:
            result = await self.interaction_repo.follow_user(db, follower_id, following_id)
        await db.commit()
        # 关注通知 arq 任务
        if result:
            unique_key = f"follow:{following_id}:{follower_id}"
            await arq_pool.enqueue_job("create_notification_task", "follow", follower_id, following_id, None, following_id, None, unique_key)
        return result

    # 关注列表
    async def get_following_list(self, db: AsyncSession, user_id: int, skip: int = 0, limit: int = 20) -> tuple:
        if skip == 0 and limit == 20:
            following_list, total = await self.interaction_repo.get_following_list_cached(db, user_id)
        else:
            following_list, total = await self.interaction_repo.get_following_list(db, user_id, skip, limit)
        following_list = [UserInfo.model_validate(following) for following in following_list]
        return following_list, total

    # 粉丝列表
    async def get_follower_list(self, db: AsyncSession, user_id: int, skip: int = 0, limit: int = 20) -> tuple:
        if skip == 0 and limit == 20:
            follower_list, total = await self.interaction_repo.get_follower_list_cached(db, user_id)
        else:
            follower_list, total = await self.interaction_repo.get_follower_list(db, user_id, skip, limit)
        follower_list = [UserInfo.model_validate(follower) for follower in follower_list]
        return follower_list, total
