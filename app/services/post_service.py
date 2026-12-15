from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, exists
from typing import Optional
from typing import Literal
from datetime import datetime, timezone
from arq import ArqRedis

from app.core.redis_client import redis_client
from app.models.user import User, UserRole
from app.models.post import Post, PostStatus, PostSection
from app.models.tag import Tag
from app.models.association import post_tag, user_bookmark
from app.schemas.post_schema import PostCreate, PostList, PostSummary, PostUpdate
from app.repositories.post_repo import PostRepository, POST_KEY_PREFIX
from app.exceptions import BadRequestError, PermissionError, NotFoundError, ConflictError
from app.core.config import settings
from app.repositories.hot_repo import post_id_to_member
from app.utils.redis_utils import mark_post_hot_dirty

POST_VIEW_USER_KEY_PREFIX = "post_view_user"
POST_VIEW_COUNT_KEY_PREFIX = "post_view_count"
POST_VIEW_DELTA_KEY_PREFIX = "post_view_delta"
        
class PostService:
    # 初始化
    def __init__(self, post_repo: PostRepository):
        self.post_repo = post_repo

    # 处理标签-工具函数
    async def create_or_get_tags(self, db: AsyncSession, tag_names: list[str]) -> list[Tag]:
        existing_tags = await self.post_repo.tags_exist(db, tag_names)
        existing_tag_names = {tag.name for tag in existing_tags}
        new_tag_names = set(tag_names) - existing_tag_names
        if new_tag_names:
            new_tags = await self.post_repo.create_tags(db, list(new_tag_names))
        else:
            new_tags = []
        tags = existing_tags + new_tags
        return tags
    # 创建文章
    async def create_post(self, db: AsyncSession, current_user: User, post_in: PostCreate, arq_pool: ArqRedis) -> Post:
        # 先提取标签并去重
        unique_tag_names = []
        if post_in.tag_names:
            unique_tag_names = list(set(post_in.tag_names))

        # 其它数据构造文章数据
        post_data = {**post_in.model_dump(exclude={"tag_names"}), "author_id": current_user.id} 

        # 1. 创建文章
        post = await self.post_repo.create_post(db, post_data)

        # 2. 处理标签: 去重、创建新标签、更新文章-标签关联
        if unique_tag_names:
            tags = await self.create_or_get_tags(db, unique_tag_names)
            tag_ids = [tag.id for tag in tags]
            
            await self.post_repo.update_post_tags(db, post.id, tag_ids)

        # 3. 更新用户信息/发帖数量
        if post_in.post_status == PostStatus.PUBLISHED:

            await self.post_repo.increase_posts_count(db, current_user.id)

        await db.commit()
        post = await self.get_post(db, post.id)

        # 4. feed 流推送
        if post_in.post_status == PostStatus.PUBLISHED:
            await arq_pool.enqueue_job('push_feed_task', post.id, current_user.id, post.created_at)

        return post
        
    # 获取文章列表
    # 获取/搜索文章列表
    async def get_posts(
            self, 
            db: AsyncSession, 
            section: Optional[PostSection] = None, #= Query(None, description="文章分类"),
            author_id: Optional[int] = None,
            search_type: Literal["general", "author", "title", "content"] = "general",
            keyword: Optional[str] = None, #= Query(None, description="搜索关键词"),
            skip: int = 0, #= Query(0, ge=0, description="跳过的记录数"),
            limit: int = 20, #= Query(20, ge=1, le=100, description="每页记录数"),                 
            sorted_by: Literal["revelance", "created_at", "last_comment_time"] = "created_at",
            sort_order: Literal["asc", "desc"] = "desc"
        ) -> PostList | None:

        # 标签子查询
        tag_subq = (
            select(post_tag.c.post_id, func.array_agg(Tag.name).label("tags"))
            .join(Tag, post_tag.c.tag_id == Tag.id)
            .group_by(post_tag.c.post_id)
            .subquery()
        )

        # 基础查询
        stmt = (select(
            Post.id,
            Post.title,
            User.user_name.label("author_name"),
            Post.post_status,
            Post.post_section,
            Post.is_essence,
            Post.is_pinned,
            Post.views_count,
            tag_subq.c.tags,
            Post.likes_count,
            Post.comments_count,
            Post.created_at,
            Post.updated_at,
            Post.last_comment_time
        ).join(User, User.id == Post.author_id)
        .outerjoin(tag_subq, tag_subq.c.post_id == Post.id)
        .where(Post.post_status.in_([PostStatus.PUBLISHED, PostStatus.LOCKED]))
        )

        # 文章分类
        if section:
            stmt = stmt.where(Post.post_section == section)

        # 作者文章列表
        if author_id:
            stmt = stmt.where(Post.author_id == author_id)

        # 排序字段映射
        
        sort_field_map = {
            "created_at": Post.created_at,
            "last_comment_time": Post.last_comment_time
        }

        # 搜索列表
        if keyword:
            # 构建查询词
            search_query = func.plainto_tsquery("chinese", keyword)

            # 构建搜索向量
            if search_type == "general":
                search_vector = func.to_tsvector("chinese", Post.title + " " + Post.content)
            elif search_type == "author":
                search_vector = func.to_tsvector("chinese", User.user_name)
            elif search_type == "title":
                search_vector = func.to_tsvector("chinese", Post.title)
            elif search_type == "content":
                search_vector = func.to_tsvector("chinese", Post.content)
            

            stmt = stmt.add_columns(
                func.ts_rank(search_vector, search_query).label("rank")
            ).where(search_vector.op('@@')(search_query))

            sort_field_map["revelance"] = func.ts_rank(search_vector, search_query)


        # 获得排序字段
        sorted_field = sort_field_map.get(sorted_by)
        # 排序
        if sort_order == "asc":
            stmt = stmt.order_by(sorted_field.asc())
        elif sort_order == "desc":
            stmt = stmt.order_by(sorted_field.desc())

        summary_list, total = await self.post_repo.get_posts(db, stmt, skip, limit)
            
        posts = [PostSummary.model_validate(post._mapping) for post in summary_list]
        

        result = PostList(
            total=total,
            posts=posts,
            page=skip/limit + 1,
            size=limit
        )
        
        return result

    # 获取文章详情
    async def get_post(self, db: AsyncSession, post_id: int):
        post = await self.post_repo.get_post_by_id(db, post_id)
        if post is None or post.post_status == PostStatus.DELETED:
            raise NotFoundError("文章不存在")
        
        return post

    # 浏览文章+1
    async def view_post(self, db: AsyncSession, post_id: int, current_user_id: Optional[int]):
        post = await self.get_post(db, post_id)
        # 未登录用户直接返回
        if current_user_id is None:
            return post

        view_user_key = f"{POST_VIEW_USER_KEY_PREFIX}:{post_id}"
        is_new = await redis_client.sadd(view_user_key, current_user_id)
        # 已浏览过该文章的用户直接返回
        if not is_new:
            return post
        # 更新文章缓存中的浏览量字段，若有，则+1
        post_key = f"{POST_KEY_PREFIX}:{post_id}"
        if await redis_client.exists(post_key):
            await redis_client.hincrby(post_key, "views_count", 1)
        # 缓存浏览数增量 +1
        delta_key = f"{POST_VIEW_DELTA_KEY_PREFIX}:{post_id}"
        await redis_client.incr(delta_key)

        # 标记“这个帖子有待刷回的增量”
        await redis_client.sadd("post:view:dirty", post_id)

        return post


    # 更新文章
    async def update_post(self, db: AsyncSession, post_id: int, post_in: PostUpdate, current_user: User) -> Post | None:
        # 先查询文章
        post = await self.get_post(db, post_id)

        # 检查权限及状态
        if post.author_id != current_user.id:
            raise PermissionError("无权限更新文章")
        if post.post_status == PostStatus.DELETED:
            raise NotFoundError("文章不存在")
        if post.post_status == PostStatus.LOCKED:
            raise ConflictError("文章已锁定")
        if post.post_status == PostStatus.PUBLISHED and post_in.post_status == PostStatus.DRAFT:
            raise BadRequestError("已发布文章无法改为草稿")
        if post_in.post_status == PostStatus.LOCKED or post_in.post_status == PostStatus.DELETED:
            raise BadRequestError("操作不允许")
        # 提取原标签
        if post.tags:
            pre_tag_names = set(post.tags)
        else:
            pre_tag_names = set()
        # 提取新标签
        if 'tag_names' in post_in.model_fields_set:
            tag_names = list(set(post_in.tag_names))
        else:
            tag_names = []
        # 提取新标题、内容等
        update_data = {**post_in.model_dump(exclude_unset=True, exclude={"tag_names"})}
        # 对比更新，只更新改变的字段
        
        changed_data = {}
        for field, value in update_data.items():
            if getattr(post, field) != value:                
                changed_data[field] = value

        tags_changed = False
        if pre_tag_names != set(tag_names):
            tags_changed = True

        if changed_data or tags_changed:
            changed_data['updated_at'] = datetime.now(timezone.utc)
            post = await self.post_repo.update_post(db, post_id, changed_data)
            await db.refresh(post, attribute_names=["author"])

        # 处理标签

        if tags_changed:
            if tag_names:
                tags = await self.create_or_get_tags(db, tag_names)
            else:
                tags = []
            tag_ids = [tag.id for tag in tags]
            await self.post_repo.update_post_tags(db, post.id, tag_ids)
            await db.refresh(post, attribute_names=["tags"])

        await db.commit()
        
        new_post = await self.get_post(db, post_id)
        return new_post

    # 删除文章
    # 软删除：将文章状态改为删除


    # 管理员删除文章
    async def admin_delete_post(self, db: AsyncSession, post_id: int, current_user: User, detail: str, arq_pool: ArqRedis):
        if current_user.role not in [UserRole.ADMIN, UserRole.SUPER_ADMIN]:
            raise PermissionError("无管理员权限")
        post = await self.get_post(db, post_id)
        if not post or post.post_status == PostStatus.DELETED:
            raise NotFoundError("文章不存在")
        pre_status = post.post_status
        author_id = post.author_id
        author = await db.get(User, author_id)
        if author.role in [UserRole.ADMIN, UserRole.SUPER_ADMIN]:
            raise PermissionError("管理员无法删除管理员文章")
        delete_data = {
            "deleted_at": datetime.now(timezone.utc),
            "deleted_by_id": current_user.id,
            "post_status": PostStatus.DELETED
        }
        await self.post_repo.soft_delete_post(db, post_id, delete_data)
        if pre_status in [PostStatus.PUBLISHED, PostStatus.LOCKED]:
            await self.post_repo.decrease_posts_count(db, author_id)
            await self.post_repo.decrease_bookmarks_count(db, post_id)
        await db.commit()

        # 删除后从热门榜移除，避免榜单返回已删除帖子
        await redis_client.zrem(settings.hot_zset_key, post_id_to_member(post_id))

        # ARQ任务，通知用户文章已被删除
        await arq_pool.enqueue_job(
            "create_notification_task", 
            "post_delete",
            current_user.id,     # 触发者：管理员
            author_id,           # 接收者：文章作者
            None,                # source_id：无
            post_id,             # target_id：文章ID
            detail,                # detail：无
            f"post_delete:{post_id}:{current_user.id}",
        )

    # 管理员恢复文章
    async def admin_restore_post(self, db: AsyncSession, post_id: int, current_user: User, detail: str, arq_pool: ArqRedis):
        # 1. 检查权限、状态
        if current_user.role not in [UserRole.ADMIN, UserRole.SUPER_ADMIN]:
            raise PermissionError("无管理员权限")
        post = await self.post_repo.get_post_by_id(db, post_id)
        if not post:
            raise NotFoundError("文章不存在")
        author_id = post.author_id
        if post.post_status != PostStatus.DELETED:
            raise BadRequestError("非删除状态的文章无法恢复")
        author = await db.get(User, author_id)
        if author.role == UserRole.ADMIN:
            raise PermissionError("管理员无法恢复管理员文章")
        # 2. 恢复文章
        restore_data = {
            "deleted_at": None,
            "deleted_by_id": None,
            "post_status": PostStatus.PUBLISHED
        }
        await self.post_repo.restore_post(db, post_id, restore_data)
        await self.post_repo.increase_posts_count(db, author_id)
        await self.post_repo.increase_bookmarks_count(db, post_id)
        await db.commit()

        # 恢复后重新参与热度计算
        await mark_post_hot_dirty(post_id)
        post = await self.get_post(db, post_id)

        # arq 任务，通知用户文章已被恢复
        await arq_pool.enqueue_job(
            "create_notification_task", 
            "post_restore",
            current_user.id,     # 触发者：管理员
            author_id,           # 接收者：文章作者
            None,                # source_id：无
            post_id,             # target_id：文章ID
            detail,                # detail：无
            f"post_restore:{post_id}:{current_user.id}",
        )
        return post

    # 作者删除文章
    async def author_delete_post(self, db: AsyncSession, post_id: int, current_user: User):
        # 1. 检查权限、状态
        post = await self.get_post(db, post_id)
        pre_status = post.post_status
        if post.author_id != current_user.id:
            raise PermissionError("无删除权限")
        if post.post_status == PostStatus.DELETED:
            raise NotFoundError("文章不存在")
        # 2. 删除文章
        delete_data = {
            "deleted_at": datetime.now(timezone.utc),
            "deleted_by_id": current_user.id,
            "post_status": PostStatus.DELETED
        }
        await self.post_repo.soft_delete_post(db, post_id, delete_data)
        if pre_status == PostStatus.PUBLISHED or pre_status == PostStatus.LOCKED:
            await self.post_repo.decrease_posts_count(db, current_user.id)
            await self.post_repo.decrease_bookmarks_count(db, post_id)
        await db.commit()

        # 删除后从热门榜移除，避免榜单返回已删除帖子
        await redis_client.zrem(settings.hot_zset_key, post_id_to_member(post_id))

    # 收藏文章列表
    async def get_bookmarked_posts(self, db: AsyncSession, user_id: int, skip: int = 0, limit: int = 20):
        # 需利用get_posts代码
        # 标签子查询
        tag_subq = (
            select(post_tag.c.post_id, func.array_agg(Tag.name).label("tags"))
            .join(Tag, Tag.id == post_tag.c.tag_id)
            .group_by(post_tag.c.post_id)
            .subquery()
        )

        stmt = (
            select(
                Post.id,
                Post.title,
                User.user_name.label("author_name"),
                Post.post_status,
                Post.post_section,
                tag_subq.c.tags,
                Post.likes_count,
                Post.comments_count,
                Post.created_at,
                Post.updated_at,
                Post.last_comment_time
            ).join(User, User.id == Post.author_id)
            .outerjoin(tag_subq, tag_subq.c.post_id == Post.id)
            .where(
                Post.post_status.in_([PostStatus.PUBLISHED, PostStatus.LOCKED]), 
                exists().where(user_bookmark.c.post_id == Post.id, user_bookmark.c.user_id == user_id)
            )
        )
        stmt = stmt.order_by(Post.created_at.desc())
        summary_list, total = await self.post_repo.get_posts(db, stmt, skip, limit)
        posts = [PostSummary.model_validate(summary._mapping) for summary in summary_list]
        result = PostList(page=skip // limit + 1, posts=posts, size=limit, total=total)
        return PostList.model_validate(result)

    # 管理员将文章添加/取消精华
    async def set_post_essence(self, db: AsyncSession, post_id: int, is_essence: bool, admin: User, arq_pool: ArqRedis):
        # 1. 检查权限、状态
        if admin.role not in [UserRole.ADMIN, UserRole.SUPER_ADMIN]:
            raise PermissionError("无管理员权限")
        post = await self.post_repo.get_post_by_id(db, post_id)
        if not post:
            raise NotFoundError("文章不存在")
        if post.post_status != PostStatus.PUBLISHED:
            raise BadRequestError("非发布状态的文章无法设为精华")
        # 2. 幂等：状态一致直接返回，不重复发通知
        if bool(post.is_essence) == is_essence:
            return post
        # 3. 设置精华/取消精华
        await self.post_repo.update_post(db, post_id, {"is_essence": is_essence})
        await db.commit()

        # arq 任务，通知用户文章已被设为精华
        if is_essence:
            await arq_pool.enqueue_job(
                "create_notification_task", 
                "essence",
                admin.id,            # 触发者：管理员
                post.author_id,      # 接收者：文章作者
                None,                # source_id：无
                post_id,             # target_id：文章ID
                None,              # detail：无
                f"essence:{post_id}:{admin.id}",
            )
        return await self.get_post(db, post_id)

    async def set_post_pinned(self, db: AsyncSession, post_id: int, is_pinned: bool, admin: User, arq_pool: ArqRedis):
        # 1. 检查权限、状态
        if admin.role not in [UserRole.ADMIN, UserRole.SUPER_ADMIN]:
            raise PermissionError("无管理员权限")
        post = await self.post_repo.get_post_by_id(db, post_id)
        if not post:
            raise NotFoundError("文章不存在")
        if post.post_status != PostStatus.PUBLISHED:
            raise BadRequestError("非发布状态的文章无法设为置顶")
        # 2. 幂等：状态一致直接返回，不重复发通知
        if bool(post.is_pinned) == is_pinned:
            return post
        # 3. 设置置顶/取消置顶
        await self.post_repo.update_post(db, post_id, {"is_pinned": is_pinned})
        await db.commit()

        # arq 任务，通知用户文章已被置顶
        if is_pinned:
            await arq_pool.enqueue_job(
                "create_notification_task", 
                "pin",
                admin.id,            # 触发者：管理员
                post.author_id,      # 接收者：文章作者
                None,                # source_id：无
                post_id,             # target_id：文章ID
                None,                # detail：无
                f"pin:{post_id}:{admin.id}",
            )
        return await self.get_post(db, post_id)
