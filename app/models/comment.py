from sqlalchemy import Integer, String, DateTime, ForeignKey, Text
from sqlalchemy.orm import relationship, Mapped, mapped_column
from sqlalchemy import Enum as SAEnum
from enum import Enum
from datetime import datetime, timezone
from typing import Optional

from app.core.database import Base

# 评论状态枚举
class CommentStatus(str, Enum):
    PUBLISHED = "published"
    DELETED = "deleted"
    HIDDEN = "hidden"

class Comment(Base):
    # 表名
    __tablename__ = "comments"

    # 字段
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    comment_status: Mapped[CommentStatus] = mapped_column(SAEnum(CommentStatus), server_default=CommentStatus.PUBLISHED.name)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    post_id: Mapped[int] = mapped_column(Integer, ForeignKey("posts.id"), nullable=False, index=True)
    floor_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    parent_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("comments.id"), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    likes_count: Mapped[int] = mapped_column(Integer, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # 关系
    commentator = relationship("User", foreign_keys=[user_id])
    liked_by = relationship("User", secondary="comment_like", back_populates="liked_comments")