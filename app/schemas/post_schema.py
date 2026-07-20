from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime

from app.models.post import PostStatus, PostSection, PostLevel
from app.models.tag import Tag

# 创建文章数据模型
class PostCreate(BaseModel):
    title: str = Field(..., max_length=255, description="文章标题")
    content: str = Field(..., max_length=50000, description="文章内容")
    post_status: Optional[PostStatus] = Field(None, description="发布状态")
    post_section: Optional[PostSection] = Field(None, description="文章分类")
    tags: Optional[List[str]] = Field(None, description="标签名列表")


# 文章响应数据模型
class PostResponse(BaseModel):
    id: int = Field(..., description="文章ID")
    title: str = Field(..., max_length=255, description="文章标题")
    content: str = Field(..., max_length=50000, description="文章内容")
    user_id: int = Field(..., description="用户ID")
    post_status: PostStatus = Field(..., description="发布状态")
    post_section: PostSection = Field(..., description="文章分类")
    tags: Optional[List[str]] = Field(None, description="文章标签")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")

    class Config:
        from_attributes = True

# 文章概要数据模型
class PostSummary(BaseModel):
    id: int = Field(..., description="文章ID")
    title: str = Field(..., max_length=255, description="文章标题")
    author_name: str = Field(..., description="用户名")
    post_status: PostStatus = Field(..., description="发布状态")
    post_section: PostSection = Field(..., description="文章分类")
    tags: Optional[List[str]] = Field(None, description="文章标签")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")
    last_comment_time: datetime = Field(..., description="最后评论时间")