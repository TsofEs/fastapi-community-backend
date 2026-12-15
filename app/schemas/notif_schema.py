from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, List
from datetime import datetime

# 站内信创建数据模型
class MessageCreate(BaseModel):
    parent_id: Optional[str] = Field(None, description="父消息ID")
    receiver_id: int = Field(..., description="接收人ID")
    content: str = Field(..., min_length=5, max_length=255, description="消息内容")

# 通知返回数据模型
class NotificationInfo(BaseModel):
    id: int = Field(..., description="通知ID")
    action_type: Optional[str] = Field(None, description="通知操作类型")
    actions_count: int = Field(..., description="聚合类通知计数")
    actor_ids: list[int] = Field(..., description="操作发起者ID列表")
    receiver_id: int = Field(..., description="接收人ID")
    target_id: Optional[int] = Field(None, description="目标ID")
    content: str = Field(..., description="通知内容")
    is_read: bool = Field(..., description="是否已读")
    read_at: Optional[datetime] = Field(None, description="阅读时间")
    created_at: datetime = Field(..., description="创建时间")
    last_updated_at: datetime = Field(..., description="最后更新时间")

    model_config = ConfigDict(
        from_attributes=True
    )

# 通知列表数据模型
class NotificationList(BaseModel):
    total: int = Field(..., description="通知总数")
    notifications: List[NotificationInfo] = Field(..., description="通知列表")