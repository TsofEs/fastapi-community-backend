from pydantic import BaseModel, Field, field_validator, ConfigDict
from datetime import datetime
from typing import Optional

from app.models.comment import CommentStatus

# 创建评论数据模型
class CommentCreate(BaseModel):
    post_id: int = Field(..., description="文章ID")
    parent_id: Optional[int] = Field(None, description="父级评论ID")
    content: str = Field(..., min_length=5, max_length=50000, description="评论内容")

# 评论模型
class CommentResponse(BaseModel):
    id: int = Field(..., description="评论ID")
    comment_status: CommentStatus = Field(..., description="评论状态")
    commentator: str = Field(..., description="评论用户名")
    user_id: int = Field(..., description="评论用户ID")
    post_id: int = Field(..., description="文章ID")
    floor_number: Optional[int] = Field(None, description="楼层数")
    parent_id: Optional[int] = Field(None, description="父级评论ID")
    content: str = Field(..., min_length=5, max_length=50000, description="评论内容")
    likes_count: int = Field(..., description="点赞数")
    is_liked: bool = Field(False, description="是否点赞")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: Optional[datetime] = Field(None, description="更新时间")

    @field_validator("commentator", mode="before")
    @classmethod
    def extract_commentator(cls, v) -> str:
        if hasattr(v, "user_name"):
            return v.user_name
        return v

    model_config = ConfigDict(
        from_attributes=True
    )

# 评论列表模型
class CommentList(BaseModel):
    total: int = Field(0, description="总评论数")
    comment_tree: list = Field([], description="评论树")
    page: int = Field(..., description="当前页码")
    size: int = Field(..., description="每页记录数")

# 更新评论模型
class CommentUpdate(BaseModel):
    content: str = Field(..., min_length=5, max_length=50000, description="评论内容")