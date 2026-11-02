import json
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, update, delete, and_, or_, insert, Select, not_
from sqlalchemy.orm import selectinload
from typing import Literal, Optional
from sqlalchemy.orm import InstrumentedAttribute

from app.models.post import Post, PostStatus, PostSection
from app.models.tag import Tag
from app.models.user import User
from app.models.comment import Comment
from app.models.association import post_tag
from app.schemas.post_schema import PostResponse
from app.core.redis_client import redis_client
from app.models.association import user_bookmark

POST_KEY_PREFIX = "post:"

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
    async def update_post_tags(self, db: AsyncSession, post_id: int, tag_ids: list[int]):
    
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
    # 搜索文章列表
    async def get_posts(
            self,
            db: AsyncSession,
            stmt: Select,
            skip: int = 0,
            limit: int = 20
    ):
        count_stmt = (select(func.count()).select_from(stmt.subquery()))
        result = await db.execute(stmt.offset(skip).limit(limit))
        count = await db.execute(count_stmt)
        return result.all(), count.scalar()

        

    # 获取文章详情
    async def get_post_by_id(self, db: AsyncSession, post_id: int) -> Post | None:
        cache_key = f"{POST_KEY_PREFIX}:{post_id}"
        cached_post = await redis_client.hgetall(cache_key)
        #await redis_client.delete("test_key")
        if cached_post:
            await redis_client.expire(cache_key, 600)
            decoded_post = {}
            for k, v in cached_post.items():
                key = k.decode() if isinstance(k, bytes) else k
                value = v.decode() if isinstance(v, bytes) else v
                decoded_post[key] = value
            if "tags" in decoded_post:
                decoded_post["tags"] = json.loads(decoded_post["tags"])
            decoded_post["is_liked"] = json.loads(decoded_post["is_liked"])
            decoded_post["is_bookmarked"] = json.loads(decoded_post["is_bookmarked"])
            post = PostResponse.model_validate(decoded_post)
            return post
        
        result = await db.execute(select(Post).where(Post.id == post_id).options(selectinload(Post.tags), selectinload(Post.author)))        
        post = result.scalar_one_or_none()
        if post is None:
            return None

        data = PostResponse.model_validate(post).model_dump()
        if "tags" in data:
            data["tags"] = json.dumps(data["tags"])
        data["is_liked"] = json.dumps(data["is_liked"])
        data["is_bookmarked"] = json.dumps(data["is_bookmarked"])
        await redis_client.hset(cache_key, mapping=data)
        await redis_client.expire(cache_key, 600)
        return PostResponse.model_validate(post)

    # 更新文章
    async def update_post(self, db: AsyncSession, post_id: int, update_data: dict):
        result = await db.execute(
            update(Post)
            .where(
                Post.id == post_id,
            )
            .values(update_data)
            .returning(Post)
        )
        await db.flush()
        post= result.scalar_one_or_none()
        cached_key = f"{POST_KEY_PREFIX}:{post_id}"
        await redis_client.delete(cached_key)
        return post

    # 软删除文章
    async def soft_delete_post(self, db: AsyncSession, post_id: int, delete_data: dict):
        await db.execute(
            update(Post)
            .where(
                Post.id == post_id,
            ).values(delete_data)
        )
        await db.flush()
        cached_key = f"{POST_KEY_PREFIX}:{post_id}"
        await redis_client.delete(cached_key)

    # 恢复文章
    async def restore_post(self, db: AsyncSession, post_id: int, restore_data: dict):
        result = await db.execute(
            update(Post)
            .where(
                Post.id == post_id,
            ).values(restore_data)
            .returning(Post)
        )
        post = result.scalar_one_or_none()
        await db.flush()
        cached_key = f"{POST_KEY_PREFIX}:{post_id}"
        await redis_client.delete(cached_key)
        return post

    # 增加用户文章数量
    async def increase_posts_count(self, db: AsyncSession, user_id: int) -> None:
        await db.execute(update(User).where(User.id == user_id).values(posts_count = User.posts_count + 1))
        await db.flush()

    # 减少用户文章数量
    async def decrease_posts_count(self, db: AsyncSession, user_id: int) -> None:
        await db.execute(update(User).where(User.id == user_id).values(posts_count = User.posts_count - 1))
        await db.flush()

    # 删贴时减少所有用户文章收藏数
    async def decrease_bookmarks_count(self, db: AsyncSession, post_id: int) -> None:
        user_search = await db.execute(select(user_bookmark.c.user_id).where(user_bookmark.c.post_id == post_id))
        user_ids = user_search.scalars().all()
        await db.execute(update(User).where(User.id.in_(user_ids)).values(bookmarks_count = User.bookmarks_count - 1))
        await db.flush()

    # 恢复文章时增加所有用户文章收藏数
    async def increase_bookmarks_count(self, db: AsyncSession, post_id: int) -> None:
        user_search = await db.execute(select(user_bookmark.c.user_id).where(user_bookmark.c.post_id == post_id))
        user_ids = user_search.scalars().all()
        await db.execute(update(User).where(User.id.in_(user_ids)).values(bookmarks_count = User.bookmarks_count + 1))
        await db.flush()
