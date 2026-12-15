from pydantic import BaseModel, Field, field_validator, field_serializer, ConfigDict
from typing import Optional, List
from datetime import datetime

from app.models.post import PostStatus, PostSection
from app.models.tag import Tag

# 创建文章数据模型
class PostCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255, description="文章标题")
    content: str = Field(..., min_length=1, max_length=50000, description="文章内容")
    post_status: Optional[PostStatus] = Field(None, description="发布状态")
    post_section: Optional[PostSection] = Field(None, description="文章分类")
    tag_names: Optional[List[str]] = Field(None, description="标签名列表")

# 更新文章数据模型
class PostUpdate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255, description="文章标题")
    content: str = Field(..., min_length=1, max_length=50000, description="文章内容")
    post_status: PostStatus = Field(..., description="发布状态")
    post_section: PostSection = Field(..., description="文章分类")
    tag_names: Optional[List[str]] = Field(None, description="标签名列表")

# 文章响应数据模型
class PostResponse(BaseModel):
    id: int = Field(..., description="文章ID")
    title: str = Field(..., max_length=255, description="文章标题")
    content: str = Field(..., max_length=50000, description="文章内容")
    author_id: int = Field(..., description="作者ID")
    author: str = Field(..., description="用户名")
    post_status: PostStatus = Field(..., description="发布状态")
    is_pinned: bool = Field(False, description="是否置顶")
    is_essence: bool = Field(False, description="是否精华")
    views_count: int = Field(..., description="浏览数")
    post_section: PostSection = Field(..., description="文章分类")
    tags: List[str] = Field(None, description="文章标签")
    likes_count: int = Field(..., description="点赞数")
    is_liked: bool = Field(False, description="是否点赞")
    comments_count: int = Field(..., description="评论数")
    bookmarked_count: int = Field(..., description="收藏数")
    is_bookmarked: bool = Field(False, description="是否收藏")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")

    # tags 对象转换为标签名称列表
    @field_validator("tags", mode="before")
    @classmethod
    def extract_tag_names(cls, v):
        if v and hasattr(v[0], "name"):
            return [tag.name for tag in v]
        return v
    # author 对象转换为用户名
    @field_validator("author", mode="before")
    @classmethod
    def extract_author_name(cls, v):
        if v and hasattr(v, "user_name"):
            return v.user_name
        return v

    @field_serializer("created_at")
    def serialize_created_at(self, dt: datetime) -> str:
        return dt.isoformat()
    @field_serializer("updated_at")
    def serialize_updated_at(self, dt: datetime) -> str:
        return dt.isoformat()

    model_config = ConfigDict(
        from_attributes=True
    )


# 文章概要数据模型
class PostSummary(BaseModel):
    id: int = Field(..., description="文章ID")
    title: str = Field(..., max_length=255, description="文章标题")
    author_name: str = Field(..., description="用户名")
    post_status: PostStatus = Field(..., description="发布状态")
    is_pinned: bool = Field(False, description="是否置顶")
    is_essence: bool = Field(False, description="是否精华")
    views_count: int = Field(..., description="浏览数")
    post_section: PostSection = Field(..., description="文章分类")
    tags: Optional[List[str]] = Field(None, description="文章标签")
    likes_count: int = Field(..., description="点赞数")
    comments_count: int = Field(..., description="评论数")
    created_at: datetime = Field(..., description="创建时间")
    updated_at: datetime = Field(..., description="更新时间")
    last_comment_time: datetime = Field(..., description="最后评论时间")
    rank: Optional[float] = Field(None, description="相似度")

    # tags 对象转换为标签名称列表
    @field_validator("tags", mode="before")
    @classmethod
    def extract_tag_names(cls, v):
        if v and hasattr(v[0], "name"):
            return [tag.name for tag in v]
        return v

# 文章列表数据模型
class PostList(BaseModel):
    total: int = Field(..., description="总记录数")
    posts: List[PostSummary] = Field(..., description="文章列表")
    page: int = Field(..., description="当前页码")
    size: int = Field(..., description="每页记录数")

# 热门贴条目：文章摘要 + 热度分
class HotPostItem(PostSummary):
    heat_score: float = Field(..., description="热度分")

# 热门贴排行榜响应（游标分页）
class HotPostList(BaseModel):
    posts: List[HotPostItem] = Field(..., description="热门贴列表")
    next_cursor: Optional[str] = Field(None, description="下一页游标，为空表示没有更多")
    has_more: bool = Field(..., description="是否还有下一页")

