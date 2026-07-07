from sqlalchemy import Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import relationship, Mapped, mapped_column
from enum import Enum
from sqlalchemy import Enum as SAEnum
from datetime import datetime, timezone
from typing import Optional

from app.core.database import Base

# 帖子状态枚举
class PostStatus(str, Enum):
    DRAFT = "draft"
    PUBLISHED = "published"
    LOCKED = "locked"
    DELETED = "deleted"

# 帖子热度枚举
class PostLevel(str, Enum):
    NORMAL = "normal"
    ESSENCE = "essence"
    PINNED = "pinned"
    HOT = "hot"

class Post(Base):
    # 表名
    __tablename__ = "posts"

    # 字段
    id : Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    post_status: Mapped[PostStatus] = mapped_column(SAEnum(PostStatus), server_default=PostStatus.DRAFT.name)
    post_level: Mapped[PostLevel] = mapped_column(SAEnum(PostLevel), server_default=PostLevel.NORMAL.name)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # 关系
    bookmarked_by = relationship("User", secondary="user_bookmark", back_populates="bookmarks")
    liked_by = relationship("User", secondary="post_like", back_populates="liked_posts")
    tags = relationship("Tag", secondary="post_tag", back_populates="posts")