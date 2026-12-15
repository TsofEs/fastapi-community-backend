import json
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, update, delete, insert, Select
from sqlalchemy.orm import selectinload

from app.models.post import Post, PostStatus
from app.models.tag import Tag
from app.models.user import User
from app.models.association import post_tag, post_like, user_bookmark
from app.schemas.post_schema import PostResponse
from app.core.redis_client import redis_client
POST_KEY_PREFIX = "post:"
POST_LIKED_USER_KEY_PREFIX = "post_liked_user:"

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
        if cached_post:
            await redis_client.expire(cache_key, 600)
            decoded_post = {}
            for k, v in cached_post.items():
                # 将 bytes 解码还原为 str
                key = k.decode() if isinstance(k, bytes) else k
                value = v.decode() if isinstance(v, bytes) else v
                # 将 JSON 字符串反序列化为 Python 对象
                try:
                    value = json.loads(value)
                except (json.JSONDecodeError, TypeError):
                    pass
                decoded_post[key] = value
 
            post = PostResponse.model_validate(decoded_post)
            if not post.tags:
                post.tags = None
            return post
        
        result = await db.execute(select(Post).where(Post.id == post_id).options(selectinload(Post.tags), selectinload(Post.author)))        
        post = result.scalar_one_or_none()
        if post is None:
            return None
        if not post.tags:
            post.tags = []

        data = PostResponse.model_validate(post).model_dump()
        # 将 list/dict/bool 类型序列化为 REDIS HSET 要求的字符串/字节
        for k, v in data.items():
            if isinstance(v, (list,dict,bool)):
                data[k] = json.dumps(v)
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
        # 删除相关缓存
        post_key = f"{POST_KEY_PREFIX}:{post_id}"
        await redis_client.delete(post_key)

        post_liked_user_key = f"{POST_LIKED_USER_KEY_PREFIX}:{post_id}"
        await redis_client.delete(post_liked_user_key)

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
        # 恢复文章点赞用户缓存
        post_liked_user_key = f"{POST_LIKED_USER_KEY_PREFIX}:{post_id}"
        liked_users = await db.execute(select(post_like.c.user_id).where(post_like.c.post_id == post_id))
        liked_user_ids = liked_users.scalars().all()
        # sadd要确保列表不为空
        if liked_user_ids:
            await redis_client.sadd(post_liked_user_key, *liked_user_ids)
        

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


