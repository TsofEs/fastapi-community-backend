from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.redis_client import redis_client
from app.repositories.feed_repo import FeedRepository
from app.schemas.feed_schema import FeedPostResponse

class FeedService:
    def __init__(self, feed_repo: FeedRepository):
        self.feed_repo = feed_repo

    async def push_to_feed(self, db: AsyncSession, post_id: int, author_id: int, created_at: datetime):
        followers_count = await self.feed_repo.get_user_followers_count(db, author_id)
        feed_push_threshold = settings.feed_push_threshold
        timestamp_ms = int(created_at.timestamp() * 1000)
        if followers_count < feed_push_threshold:
            await self.feed_repo.push_to_feed(db, post_id, author_id, timestamp_ms)
        else:
            await self.feed_repo.add_to_post_pool(db, post_id, author_id, timestamp_ms)


    async def get_user_feed(self, db: AsyncSession, user_id: int, page: int = 1, size: int = 20):
        start = (page - 1) * size
        end = start + size - 1
        push_posts = await self.feed_repo.get_user_feed(db, user_id)
        big_v_ids = await self.feed_repo.get_big_v_ids(db, user_id)
        big_v_posts = []
        for big_v_id in big_v_ids:
            posts = await self.feed_repo.pull_from_post_pool(db, big_v_id)
            big_v_posts.extend(posts)
        post_ids = list(set(push_posts + big_v_posts))
        post_ids.sort( key= lambda x: x[1], reverse=True)
        page_posts = post_ids[start:end]
        page_post_ids = [int(post_id) for post_id, _ in page_posts]
        total = len(post_ids)
        if total == 0:
            return [], 0
        page_posts = await self.feed_repo.get_feed_posts(db, page_post_ids)
        posts = [FeedPostResponse.model_validate(post) for post in page_posts]
        return posts, total