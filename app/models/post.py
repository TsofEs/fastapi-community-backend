from sqlalchemy import Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import relationship, Mapped, mapped_column
from enum import Enum
from sqlalchemy import Index, text, Enum as SAEnum
from datetime import datetime, timezone
from typing import Optional

from app.core.database import Base
from app.models.user import UserRole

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

# 帖子版块枚举
class PostSection(str, Enum):
    GENERAL = "general"
    TECHNOLOGY = "technology"
    ENTERTAINMENT = "entertainment"
    SPORTS = "sports"
    JOB = "job"
    EDUCATION = "education"
    OTHER = "other"



class Post(Base):
    # 表名
    __tablename__ = "posts"

    # 字段
    id : Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    author_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    post_status: Mapped[PostStatus] = mapped_column(SAEnum(PostStatus), server_default=PostStatus.DRAFT.name)
    post_level: Mapped[PostLevel] = mapped_column(SAEnum(PostLevel), server_default=PostLevel.NORMAL.name)
    post_section: Mapped[PostSection] = mapped_column(SAEnum(PostSection), server_default=PostSection.GENERAL.name)
    likes_count: Mapped[int] = mapped_column(Integer, server_default="0")
    comments_count: Mapped[int] = mapped_column(Integer, server_default="0")
    bookmarked_count: Mapped[int] = mapped_column(Integer, server_default="0")
    last_comment_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    max_floor: Mapped[int] = mapped_column(Integer, server_default="1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)

    # 关系
    author = relationship("User", foreign_keys=[author_id])
    comments = relationship("Comment")
    deleted_by = relationship("User", foreign_keys=[deleted_by_id])
    bookmarked_by = relationship("User", secondary="user_bookmark", back_populates="bookmarks")
    liked_by = relationship("User", secondary="post_like", back_populates="liked_posts")
    tags = relationship("Tag", secondary="post_tag", back_populates="posts")

    __table_args__ = (
        Index(
            'idx_posts_search_zh',  # 索引名
            text("to_tsvector('chinese'::regconfig, (title::text || ' '::text) || COALESCE(content, ''::text))"),
            postgresql_using='gin'
        ),
    )