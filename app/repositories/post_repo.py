from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, update, delete, and_, or_, insert

from app.models.post import Post, PostStatus, PostSection
from app.models.tag import Tag
from app.models.association import post_tag


class PostRepository:
    # 新增帖子
    async def create_post(self, db: AsyncSession, post_data: dict) -> Post:
        post = Post(**post_data)
        await db.add(post)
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
    async def update_post_tags(self, db: AsyncSession, post_id: int, tag_ids: list[int]) -> None:
        # 删除旧关联
        await db.execute(delete(post_tag).where(post_tag.c.post_id == post_id))
        # 添加新关联
        if tag_ids:
            new_data = [{"post_id": post_id, "tag_id": tag_id} for tag_id in tag_ids]
            await db.execute(insert(post_tag).values(new_data))

        await db.flush()
