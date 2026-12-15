from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime, timezone
from typing import Optional
from arq import ArqRedis

from app.models.user import User, UserRole
from app.models.comment import Comment, CommentStatus
from app.models.post import PostStatus
from app.repositories.comment_repo import CommentRepository
from app.schemas.comment_schema import CommentCreate, CommentResponse, CommentList, CommentUpdate
from app.exceptions import BadRequestError, PermissionError, NotFoundError
from app.core.redis_client import redis_client
from app.utils.redis_utils import mark_post_hot_dirty

POST_KEY_PREFIX = "post:"

class CommentService:
    # 初始化
    def __init__ (self, comment_repo: CommentRepository):
        self.comment_repo = comment_repo

    # 创建评论
    async def create_comment(self, db: AsyncSession, user_id: int, comment_in: CommentCreate, arq_pool: ArqRedis) -> Comment | None:
        post = await self.comment_repo.get_post_by_id(db, comment_in.post_id)
        if not post:
            raise BadRequestError("文章不存在，无法评论")
        if post.post_status != PostStatus.PUBLISHED:
            raise BadRequestError("文章无法评论")
        comment_data = {**comment_in.model_dump(), "user_id": user_id}
        if comment_in.parent_id:
            parent_comment = await db.get(Comment, comment_in.parent_id)
            if not parent_comment or parent_comment.comment_status != CommentStatus.PUBLISHED:
                raise BadRequestError("父级评论不存在，无法评论")
        else:
            # 根评论楼层字段递增，并更新文章楼层数
            comment_data["floor_number"] = await self.comment_repo.increase_post_floor(db, comment_in.post_id)
        
        comment = await self.comment_repo.create_comment(db, comment_data)
        await self.comment_repo.refresh_post_comment_time(db, comment.post_id, comment.created_at)
        await self.comment_repo.increase_post_comments_count(db, comment.post_id)
        # 删除文章缓存
        cache_key = f"{POST_KEY_PREFIX}:{comment.post_id}"
        await redis_client.delete(cache_key)

        await db.commit()

        # 评论数变化会影响热度，标记待重算
        await mark_post_hot_dirty(comment.post_id)
        
        comment = await self.comment_repo.get_comment_by_id(db, comment.id)

        # 执行 arq 任务：向被评论人发送通知
        if not comment.parent_id:
            action_type = "post_comment"
            receiver_id = post.author_id
            target_id = post.id
        else:
            action_type = "comment_reply"
            receiver_id = parent_comment.user_id
            target_id = parent_comment.id
        unique_key = f"{action_type}:{comment.id}"
        await arq_pool.enqueue_job("create_notification_task", action_type, user_id, receiver_id, comment.id, target_id, None, unique_key)

        return comment

    # 根评论列表
    async def get_post_comments(self, db: AsyncSession, post_id: int, skip: int = 0, limit: int = 10, current_user: Optional[User] = None) -> CommentList:
        current_user_id = current_user.id if current_user else None
        results, total = await self.comment_repo.get_post_comments(db, post_id, skip, limit, current_user_id)
        comment_tree = []
        for result in results:
            root_comment, is_liked = result
            root_comment = CommentResponse.model_validate(root_comment)
            root_comment.is_liked = is_liked
            sub_commentlist = await self.get_sub_comments(db, root_comment.id, current_user=current_user)
            sub_comments = sub_commentlist.comment_tree
            comment_tree.append({"root_comment": root_comment, "replies":sub_comments})
        
        commentlist = CommentList(comment_tree=comment_tree, page=skip // limit + 1, size=limit, total=total)
        

        return commentlist

    # 子评论列表
    async def get_sub_comments(self, db: AsyncSession, parent_id: int, skip: int = 0, limit: int = 5, current_user: Optional[User] = None) -> CommentList:
        current_user_id = current_user.id if current_user else None
        results, total = await self.comment_repo.get_sub_comments(db, parent_id, skip, limit, current_user_id)
        sub_comments = []
        for result in results:
            sub_comment, is_liked = result
            sub_comment = CommentResponse.model_validate(sub_comment)
            sub_comment.is_liked = is_liked
            sub_comments.append(sub_comment)
        sub_commentlist = CommentList(comment_tree=sub_comments, page=skip // limit + 1, size=limit, total=total)
        return sub_commentlist

    # 修改评论
    async def update_comment(self, db: AsyncSession, comment_id: int, user_id: int, comment_in: CommentUpdate) -> Comment | None:
        comment = await self.comment_repo.get_comment_by_id(db, comment_id)
        if not comment or comment.comment_status != CommentStatus.PUBLISHED:
            raise NotFoundError("评论不存在")
        if comment.user_id != user_id:
            raise PermissionError("无权修改该评论")
        updated_at = datetime.now(timezone.utc)
        update_data = {**comment_in.model_dump(), "updated_at": updated_at}
        await self.comment_repo.update_comment(db, comment.id, update_data)        
        await self.comment_repo.refresh_post_comment_time(db, comment.post_id, updated_at)
        await db.commit()
        updated_comment = await self.comment_repo.get_comment_by_id(db, comment.id)
        return CommentResponse.model_validate(updated_comment)

    # 删除评论
    # 删除评论
    async def delete_comment(self, db: AsyncSession, user_id: int, comment_id: int) -> None:
        comment = await self.comment_repo.get_comment_by_id(db, comment_id)
        if not comment or comment.comment_status != CommentStatus.PUBLISHED:
            raise NotFoundError("评论不存在")
        if comment.user_id != user_id:
            raise PermissionError("无权删除该评论")
        await self.comment_repo.delete_comment(db, comment.id)
        await self.comment_repo.decrease_post_comments_count(db, comment.post_id)
        # 删除文章缓存
        cache_key = f"{POST_KEY_PREFIX}:{comment.post_id}"
        await redis_client.delete(cache_key)
        
        await db.commit()

        # 评论数变化会影响热度，标记待重算
        await mark_post_hot_dirty(comment.post_id)

    # 管理员隐藏评论
    async def hide_comment(self, db: AsyncSession, current_user: User, comment_id: int, detail, arq_pool: ArqRedis) -> None:
        comment = await self.comment_repo.get_comment_by_id(db, comment_id)
        if not comment or comment.comment_status != CommentStatus.PUBLISHED:
            raise NotFoundError("评论不存在")
        if current_user.role != UserRole.ADMIN:
            raise PermissionError("无权隐藏该评论")
        if comment.commentator.role == UserRole.ADMIN:
            raise BadRequestError("无法隐藏管理员的评论")
        await self.comment_repo.hide_comment(db, comment.id)
        await self.comment_repo.decrease_post_comments_count(db, comment.post_id)
        await db.commit()

        # 评论数变化会影响热度，标记待重算
        await mark_post_hot_dirty(comment.post_id)

        # 执行 arq 任务：向评论作者发送通知
        await arq_pool.enqueue_job("create_notification_task", "comment_hide", current_user.id, comment.user_id, None, comment_id, detail, f"hide_comment:{comment.id}")

    # 取消隐藏
    async def cancel_hide_comment(self, db: AsyncSession, current_user: User, comment_id: int) -> None:
        comment = await self.comment_repo.get_comment_by_id(db, comment_id)
        if not comment or comment.comment_status != CommentStatus.HIDDEN:
            raise NotFoundError("评论不存在")
        if current_user.role != UserRole.ADMIN:
            raise PermissionError("无权取消隐藏该评论")
        if comment.commentator.role == UserRole.ADMIN:
            raise BadRequestError("无法取消隐藏管理员的评论")
        await self.comment_repo.cancel_hide_comment(db, comment.id)
        await self.comment_repo.increase_post_comments_count(db, comment.post_id)
        await db.commit()

        # 评论数变化会影响热度，标记待重算
        await mark_post_hot_dirty(comment.post_id)

    # 查询并更新文章评论数
    async def refresh_post_comments_count(self, db: AsyncSession, post_id: int) -> int | None:
        post = await self.comment_repo.get_post_by_id(db, post_id)
        if not post:
            raise NotFoundError("文章不存在")
        count = await self.comment_repo.count_post_comments(db, post_id)
        await db.commit()
        return count



