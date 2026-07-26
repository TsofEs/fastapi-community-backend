from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, update, delete, and_, or_, insert
from sqlalchemy.orm import selectinload
from typing import Literal, Optional
from sqlalchemy.orm import InstrumentedAttribute

from app.models.post import Post, PostStatus, PostSection
from app.models.tag import Tag
from app.models.user import User
from app.models.comment import Comment
from app.models.association import post_tag


class PostRepository:
    # 新增帖子
    async def create_post(self, db: AsyncSession, post_data: dict) -> Post:
        
        post = Post(**post_data)
        db.add(post)
        await db.flush()
        await db.refresh(post)
        return post
    
    # 定时更新统计用户发帖数量
    async def count_user_posts(self, db: AsyncSession, user_id: int) -> int:
        return await db.execute(
            select(func.count())
            .select_from(Post)
            .where(
                Post.user_id == user_id,
                Post.post_status.in_([PostStatus.PUBLISHED, PostStatus.LOCKED]) # 统计发表及锁定的帖子。
            )
        ).scalar()
    
    # 查询已存在标签
    async def tags_exist(self, db: AsyncSession, tag_names: list[str]) -> list[Tag] | None:
        result = await db.execute(select(Tag).where(Tag.name.in_(tag_names)))
        return result.scalars().all()
    
    # 创建标签
    async def create_tags(self, db: AsyncSession, tag_names: list[str]) -> list[Tag]:
        tags = []
        for tag_name in tag_names:
            tag = Tag(name=tag_name)
            db.add(tag)
            tags.append(tag)
        await db.flush()
        
        
        
        return tags
    
    # 更新文章-标签关联
    #采用 Core 风格手动控制
    async def update_post_tags(self, db: AsyncSession, post_id: int, tag_ids: list[int]) -> None:
    
        # 删除旧关联
        await db.execute(delete(post_tag).where(post_tag.c.post_id == post_id))
        # 添加新关联
        if tag_ids:
            new_data = [{"post_id": post_id, "tag_id": tag_id} for tag_id in tag_ids]
            await db.execute(insert(post_tag).values(new_data))

        await db.flush()
    """
    # ORM 风格，懒加载未实现
    def update_post_tags(self, db: AsyncSession, post: Post, tags: list[Tag]) -> None:
        if tags:
            print("更新文章-标签关联方法内部")
            post.tags = tags
    """

    # 获取用户文章列表
    async def get_posts_by_author(
            self,
            db: AsyncSession,
            author_id: int,
            skip: int,
            limit: int,
            sorted_by: InstrumentedAttribute = Post.created_at,
            sort_order: Literal["asc", "desc"] = "desc"
    ):
        
        tag_subq = (
            select(post_tag.c.post_id, func.array_agg(Tag.name).label("tags"))
            .join(Tag, post_tag.c.tag_id == Tag.id)
            .group_by(post_tag.c.post_id)
            .subquery()
        )
        base_stmt = (
            select(
                Post.id,
                Post.title,
                User.user_name.label("author_name"),
                Post.post_status,
                Post.post_section,
                tag_subq.c.tags,
                Post.likes_count,
                Post.comments_count,
                Post.last_comment_time,
                Post.created_at,
                Post.updated_at                
                ).join(User, User.id == Post.author_id)
                .outerjoin(tag_subq, Post.id == tag_subq.c.post_id)
                .where(and_(Post.author_id == author_id, Post.post_status.in_([PostStatus.PUBLISHED, PostStatus.LOCKED])))
        )
        count_stmt = select(func.count()).where(and_(Post.author_id == author_id, Post.post_status.in_([PostStatus.PUBLISHED, PostStatus.LOCKED])))
        
        if sort_order == "asc":
            base_stmt = base_stmt.order_by(sorted_by.asc())
        else:
            base_stmt = base_stmt.order_by(sorted_by.desc())
        
        stmt = base_stmt.offset(skip).limit(limit)
        result = await db.execute(stmt)
        
        total = await db.execute(count_stmt)
        
        return result.all(), total.scalar()

    # 搜索文章列表
    async def get_posts(
            self,
            db: AsyncSession,
            section: Optional[PostSection] = None,
            search_type: Literal["comprehensive", "author", "title", "content"] = "comprehensive",
            skip: int = 0,
            limit: int = 20,
            sorted_by: InstrumentedAttribute = Post.created_at,
            sort_order: Literal["asc", "desc"] = "desc"
    ):
        tag_subq = (
            select(post_tag.c.post_id, func.array_agg(Tag.name).label("tags"))
            .join(Tag, post_tag.c.tag_id == Tag.id)
            .group_by(post_tag.c.post_id)
            .subquery()
        )
        base_stmt = (
            select(
                Post.id,
                Post.title,
                User.user_name.label("author_name"),
                Post.post_status,
                Post.post_section,
                tag_subq.c.tags,
                Post.likes_count,
                Post.comments_count,
                Post.last_comment_time,
                Post.created_at,
                Post.updated_at                
                ).join(User, User.id == Post.author_id)
                .outerjoin(tag_subq, Post.id == tag_subq.c.post_id)
                .where(Post.post_status.in_([PostStatus.PUBLISHED, PostStatus.LOCKED]))
        )
                
        if section:
            base_stmt = base_stmt.where(Post.post_section == section)

        count_stmt = (select(func.count()).select_from(base_stmt.subquery())) # 用基础查询创建一个子查询，统计文章数量
        if sort_order == "asc":
            base_stmt = base_stmt.order_by(sorted_by.asc())
        else:
            base_stmt = base_stmt.order_by(sorted_by.desc())
        stmt = base_stmt.offset(skip).limit(limit)
        result = await db.execute(stmt)
        total = await db.execute(count_stmt)
        
        
        return result.all(), total.scalar()

    # 获取文章详情
    async def get_post_by_id(self, db: AsyncSession, post_id: int) -> Post | None:
        result = await db.execute(select(Post).where(Post.id == post_id).options(selectinload(Post.tags)))
        
        return result.scalar_one_or_none()
