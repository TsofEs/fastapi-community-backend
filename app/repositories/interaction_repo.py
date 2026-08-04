from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, update, delete, and_, or_, union_all
from sqlalchemy.orm import selectinload
from datetime import datetime

from app.models.comment import Comment, CommentStatus
from app.models.post import Post

class InteractionRepository:
    # 点赞文章
    async def like_post(self, db: AsyncSession, post_id: int, user_id: int):
        pass