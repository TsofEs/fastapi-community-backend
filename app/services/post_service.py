from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional
from typing import Literal

from app.models.user import User
from app.models.post import Post, PostStatus, PostSection
from app.schemas.post_schema import PostCreate, PostList, PostSummary
from app.repositories.post_repo import PostRepository
from app.repositories import user_repo


class PostService:
    # 初始化
    def __init__(self, post_repo: PostRepository):
        self.post_repo = post_repo
    # 创建文章
    async def create_post(self, db: AsyncSession, current_user: User, post_in: PostCreate) -> Post:
        if post_in.tag_names:
            unique_tag_names = list(set(post_in.tag_names))

        # 构造完整文章数据
        post_data = {**post_in.model_dump(exclude={"tag_names"}), "author_id": current_user.id} # =post_in.model_dump() + {"author_id": current_user.id}
        

        # 1. 创建文章
        post = await self.post_repo.create_post(db, post_data)
        

        # 2. 处理标签: 去重、创建新标签、更新文章-标签关联
        if unique_tag_names:
            
            existing_tags = await self.post_repo.tags_exist(db, unique_tag_names)
            existing_tag_names = {tag.name for tag in existing_tags}
            
            new_tag_names = set(unique_tag_names) - set(existing_tag_names)
            
            if new_tag_names:
                new_tags = await self.post_repo.create_tags(db, list(new_tag_names))
            else:
                new_tags = []
            
            tags = existing_tags + new_tags
            tag_ids = [tag.id for tag in tags]
            
            
            
            await self.post_repo.update_post_tags(db, post.id, tag_ids)
            

        # 3. 更新用户信息/发帖数量
        if post_in.post_status == PostStatus.PUBLISHED:
            await user_repo.increase_posts_count(db, current_user.id)

        await db.commit()
        post = await self.get_post(db, post.id)
        

        return post
        
    # 获取文章列表
    # 获取用户文章列表
    async def get_posts_by_author(
            self, 
            db: AsyncSession, 
            author_id: int,
            skip: int, #= Query(0, ge=0, description="跳过的记录数"),
            limit: int, #= Query(20, ge=1, le=100, description="每页记录数"),
            sorted_by: Literal["created_at", "last_comment_time"] = "created_at",
            sort_order: Literal["asc", "desc"] = "desc"
        ) -> PostList | None:

        # 处理排序字段
        sort_field_map = {
            "created_at": Post.created_at,
            "last_comment_time": Post.last_comment_time
        }
        sorted_field = sort_field_map.get(sorted_by)
        
        # 查询作者文章列表及数量
        summary_list, total = await self.post_repo.get_posts_by_author(db, author_id, skip, limit, sorted_field, sort_order)
            
        posts = [PostSummary.model_validate(post._mapping) for post in summary_list]

        result = PostList(
            total=total,
            posts=posts,
            page=skip/limit + 1,
            size=limit
        )
        
        return result

    # 获取/搜索文章列表
    async def get_posts(
            self, 
            db: AsyncSession, 
            skip: int, #= Query(0, ge=0, description="跳过的记录数"),
            limit: int, #= Query(20, ge=1, le=100, description="每页记录数"),            
            by: Literal["general", "author", "title", "content"] = "general",
            section: Optional[PostSection] = None, #= Query(None, description="文章分类"),
            keyword: Optional[str] = None, #= Query(None, description="搜索关键词"),            
            sorted_by: Literal["revelance", "created_at", "last_comment_time"] = "revelance",
            sorted_order: Literal["asc", "desc"] = "desc"
        ) -> PostList | None:

        # 处理排序字段
        sort_field_map = {
            "revelance": None,
            "created_at": Post.created_at,
            "last_comment_time": Post.last_comment_time
        }
        sorted_field = sort_field_map.get(sorted_by)
        # 搜索作者
        if by == "author":
            summary_list, total = await self.post_repo.get_posts_by_author(db, skip, limit, keyword, section, sorted_field, sorted_order)
            
        posts = [PostSummary.model_validate(post._mapping) for post in summary_list]
        

        result = PostList(
            total=total,
            posts=posts,
            page=skip/limit + 1,
            size=limit
        )
        
        return result

    # 获取文章详情
    async def get_post(self, db: AsyncSession, post_id: int) -> Post | None:
        post = await self.post_repo.get_post_by_id(db, post_id)
        if post is None or post.post_status == PostStatus.DELETED:
            raise ValueError("文章不存在")
        
        return post