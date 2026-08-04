from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime, timezone

from app.models.user import User, UserRole
from app.models.comment import Comment, CommentStatus
from app.models.post import Post, PostStatus
from app.repositories.interaction_repo import InteractionRepository

class InteractionService:
    # 初始化
    def __init__ (self, interaction_repo: InteractionRepository):
        self.interaction_repo = interaction_repo

    # 点赞文章
