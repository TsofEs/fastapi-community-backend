from enum import Enum
from sqlalchemy import JSON, Integer, String, Boolean, DateTime, ForeignKey, Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.ext.mutable import MutableList
from typing import Optional
from datetime import datetime, timezone

from app.core.database import Base

class MessageType(str, Enum):
    """消息类型"""

    NOTIFICATION = "notification"
    MESSAGE = "message"

class MessageStatus(str, Enum):
    """消息发布状态"""

    DRAFT = "draft"
    PUBLISHED = "published"

class Message(Base):
    # 表名
    __tablename__ = "messages"

    # 字段
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    type: Mapped[MessageType] = mapped_column(SAEnum(MessageType), server_default=MessageType.NOTIFICATION.name)
    status: Mapped[MessageStatus] = mapped_column(SAEnum(MessageStatus), server_default=MessageStatus.DRAFT.name)
    action_type: Mapped[str] = mapped_column(String(255), nullable=False) # 消息动作类型
    actions_count: Mapped[int] = mapped_column(Integer, server_default="1") # 聚合类通知计数
    actor_ids: Mapped[list[int]] = mapped_column(MutableList.as_mutable(JSON), default=list)  # 触发者ID
    receiver_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), index=True, nullable=False)  # 接收者ID
    source_id: Mapped[Optional[int]] = mapped_column(Integer, index=True, nullable=True)  # 触发实体：评论ID等
    target_id: Mapped[Optional[int]] = mapped_column(Integer, index=True, nullable=True)  # 目标实体：文章ID等
    content: Mapped[str] = mapped_column(String(255), nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, server_default="false")
    read_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    last_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


