from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.models.post import Post, PostStatus
from app.schemas import post_schema
from app.repositories.post_repo import PostRepository
from app.repositories import user_repo


class PostService:
    # 初始化
    def __init__(self, post_repo: PostRepository):
        self.post_repo = post_repo
    # 创建文章
    async def create_post(self, db: AsyncSession, current_user: User, post_in: post_schema.PostCreate) -> Post:
        # 构造完整文章数据
        post_data = {**post_in.model_dump(), "user_id": current_user.id} # =post_in.model_dump() + {"user_id": current_user.id}
        # 事务流程控制
        async with db.begin():

            # 1. 创建文章
            post = await self.post_repo.create_post(db, post_data)
            # 2. 处理标签: 去重、创建新标签、更新文章-标签关联
            if post_in.tags:
                unique_tag_names = list(set(post_in.tags))
                existing_tags = await self.post_repo.tags_exist(db, unique_tag_names)
                existing_tag_names = {tag.name for tag in existing_tags}
                existing_tag_ids = {tag.id for tag in existing_tags}
                new_tag_names = set(unique_tag_names) - set(existing_tag_names)
                new_tags = await self.post_repo.create_tags(db, list(new_tag_names))
                new_tag_ids = {tag.id for tag in new_tags}
                tag_ids = existing_tag_ids + new_tag_ids
                await self.post_repo.update_post_tags(db, post.id, list(tag_ids))
            # 3. 更新用户信息/发帖数量
            if post_in.post_status == PostStatus.PUBLISHED:
                await user_repo.increase_posts_count(db, current_user.id)

        return post
        