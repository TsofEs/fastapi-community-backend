from sqlalchemy import Integer, String, DateTime
from sqlalchemy.orm import relationship, Mapped, mapped_column
from datetime import datetime, timezone
from enum import Enum
from sqlalchemy import Enum as SAEnum
from app.core.database import Base
from typing import Optional

# 角色枚举类
class UserRole(str, Enum):
    SUPER_ADMIN = "super_admin"
    ADMIN = "admin"
    MEMBER = "member"

# 账户状态枚举类
class AccountStatus(str, Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    DELETED = "deleted"


# 用户模型
class User(Base):
    # 表名
    __tablename__ = "users"

    # 字段
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    role: Mapped[UserRole] = mapped_column(SAEnum(UserRole), server_default=UserRole.MEMBER.name)
    status: Mapped[AccountStatus] = mapped_column(SAEnum(AccountStatus), server_default=AccountStatus.ACTIVE.name)
    user_name: Mapped[str] = mapped_column(String(20), unique=True, index=True, nullable=False)
    mobile_number: Mapped[Optional[str]] = mapped_column(String(20), unique=True, nullable=True)
    avatar_key: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    token_version: Mapped[int] = mapped_column(Integer, server_default="0")
    followings_count: Mapped[int] = mapped_column(Integer, server_default="0")
    followers_count: Mapped[int] = mapped_column(Integer, server_default="0")
    posts_count: Mapped[int] = mapped_column(Integer, server_default="0")
    bookmarks_count: Mapped[int] = mapped_column(Integer, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # 用户关系
    followings = relationship("User", secondary="user_follows", primaryjoin="User.id == user_follows.c.follower_id", secondaryjoin="User.id == user_follows.c.following_id", back_populates="followers")
    followers = relationship("User", secondary="user_follows", primaryjoin="User.id == user_follows.c.following_id", secondaryjoin="User.id == user_follows.c.follower_id", back_populates="followings")
    bookmarks = relationship("Post", secondary="user_bookmark", back_populates="bookmarked_by")
    liked_posts = relationship("Post", secondary="post_like", back_populates="liked_by")
    liked_comments = relationship("Comment", secondary="comment_like", back_populates="liked_by")
    