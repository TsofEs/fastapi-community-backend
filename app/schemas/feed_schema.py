from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional, List

from app.models.post import PostStatus, PostSection

class FeedPostResponse(BaseModel):
    id: int = Field(..., description="文章ID")
    title: str = Field(..., description="文章标题")
    summary: str = Field(..., description="文章摘要")
    author: str = Field(..., description="作者")
    post_status: PostStatus = Field(..., description="发布状态")
    post_section: PostSection = Field(..., description="文章分类")
    tags: Optional[List[str]] = Field(None, description="文章标签")
    likes_count: int = Field(..., description="点赞数")
    comments_count: int = Field(..., description="评论数")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")
    last_comment_time: datetime = Field(..., description="最后评论时间")