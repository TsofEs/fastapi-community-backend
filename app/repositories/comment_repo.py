from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, update, delete, and_, or_, union_all, exists
from sqlalchemy.orm import selectinload
from datetime import datetime
from typing import Optional

from app.models.comment import Comment, CommentStatus
from app.models.post import Post
from app.models.association import comment_like

class CommentRepository:
    # 查询评论文章
    async def get_post_by_id(self, db: AsyncSession, post_id: int) -> Post | None:
        post = await db.get(Post, post_id)
        return post

    # 查询评论
    async def get_comment_by_id(self, db: AsyncSession, comment_id: int) -> Comment | None:
        result = await db.execute(select(Comment).where(Comment.id == comment_id).options(selectinload(Comment.commentator)))
        return result.scalar_one_or_none()

    # 文章楼层增加+1
    async def increase_post_floor(self, db: AsyncSession, post_id: int) -> int | None:
        max_floor = await db.execute(
            update(Post)
            .where(Post.id == post_id)
            .values(max_floor=Post.max_floor + 1)
            .returning(Post.max_floor)
        )
        return max_floor.scalar_one_or_none()
    # 文章评论数增加+1
    async def increase_post_comments_count(self, db: AsyncSession, post_id: int) -> int | None:
        comments_count = await db.execute(
            update(Post)
            .where(Post.id == post_id)
            .values(comments_count=Post.comments_count + 1)
            .returning(Post.comments_count)
        )
        return comments_count.scalar_one_or_none()
    # 文章评论数减少-1
    async def decrease_post_comments_count(self, db: AsyncSession, post_id: int) -> int | None:
        comments_count = await db.execute(
            update(Post)
            .where(Post.id == post_id)
            .values(comments_count=Post.comments_count - 1)
            .returning(Post.comments_count)
        )
        return comments_count.scalar_one_or_none()
    # 定时统计文章评论数
    async def count_post_comments(self, db: AsyncSession, post_id: int) -> int | None:
        result = await db.execute(
            select(func.count())
            .where(Comment.post_id == post_id, Comment.comment_status == CommentStatus.PUBLISHED)
        )
        count = result.scalar_one_or_none()
        await db.execute(
            update(Post)
            .where(Post.id == post_id)
            .values(comments_count=count)
        )
        return count

    # 创建评论
    async def create_comment(self, db: AsyncSession, comment_data: dict) -> Comment | None:
        comment = Comment(**comment_data)
        db.add(comment)
        await db.flush()
        await db.refresh(comment)
        return comment

    # 评论列表
    async def get_post_comments(self, db: AsyncSession, post_id: int, skip: int = 0, limit: int = 10, current_user_id: Optional[int] = None):
        stmt = (select(Comment, exists().where(comment_like.c.comment_id == Comment.id, comment_like.c.user_id == current_user_id).label("is_liked"))
               .where(
                   and_(Comment.post_id == post_id, Comment.parent_id.is_(None), Comment.comment_status == CommentStatus.PUBLISHED)
               )
               .order_by(Comment.floor_number.asc())

               .options(selectinload(Comment.commentator))
        )
        total = await db.execute(select(func.count()).select_from(stmt.subquery()))
        stmt = stmt.offset(skip).limit(limit)
        result = await db.execute(stmt)
        return result.all(), total.scalar()

    # 子评论列表
    async def get_sub_comments(self, db: AsyncSession, parent_id: int, skip: int = 0, limit: int = 5, current_user_id: Optional[int] = None):
        base = (select(Comment)
                .where(Comment.parent_id == parent_id, Comment.comment_status == CommentStatus.PUBLISHED)
                .cte("sub_tree", recursive=True)
        )
        cte = (base.union_all(
            select(Comment)
            .where(Comment.parent_id == base.c.id, Comment.comment_status == CommentStatus.PUBLISHED)
        )
        )
        result = await db.execute(select(cte))
        comment_list = result.all()        
        comment_id_list = [comment.id for comment in comment_list]
        total = len(comment_list)
        result = await db.execute(
            select(Comment, exists().where(comment_like.c.comment_id == Comment.id, comment_like.c.user_id == current_user_id).label("is_liked"))
            .where(Comment.id.in_(comment_id_list))
            .options(selectinload(Comment.commentator))
            .order_by(Comment.created_at.asc())
            .offset(skip)
            .limit(limit)
        )
            
        return result.all(), total

    # 更新评论
    async def update_comment(self, db: AsyncSession, comment_id: int, update_data: dict) -> Comment | None:
        updated_comment = await db.execute(
            update(Comment)
            .where(Comment.id == comment_id)
            .values(update_data)
        )
        await db.flush()

    # 删除评论
    async def delete_comment(self, db: AsyncSession, comment_id: int):
        await db.execute(
            update(Comment)
            .where(Comment.id == comment_id)
            .values(comment_status=CommentStatus.DELETED)
        )
        await db.flush()

    # 删除评论及子评论
    async def delete_comments(self, db: AsyncSession, comment_id: int):
        pass

    # 隐藏评论
    async def hide_comment(self, db: AsyncSession, comment_id: int):
        await db.execute(
            update(Comment)
            .where(Comment.id == comment_id)
            .values(comment_status=CommentStatus.HIDDEN)
        )
        await db.flush()

    # 取消隐藏评论
    async def cancel_hide_comment(self, db: AsyncSession, comment_id: int):
        await db.execute(
            update(Comment)
            .where(Comment.id == comment_id)
            .values(comment_status=CommentStatus.PUBLISHED)
        )
        await db.flush()


    # 刷新文章最后评论时间
    async def refresh_post_comment_time(self, db: AsyncSession, post_id: int, comment_time: datetime):
        await db.execute(
            update(Post)
            .where(Post.id == post_id)
            .values(last_comment_time=comment_time)
        )
        await db.flush()