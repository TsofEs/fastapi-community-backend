import time
from app.core.database import AsyncSessionLocal
from app.repositories.feed_repo import FeedRepository
from app.services.feed_service import FeedService
from app.core.redis_client import redis_client
async def push_feed_task(ctx, post_id: int, author_id: int, timestamp):
    # 定义 feed 流后台推送任务
    feed_service = FeedService(feed_repo=FeedRepository())
    async with AsyncSessionLocal() as db:
        await feed_service.push_to_feed(db, post_id, author_id, timestamp)
    return f"Feed 流推送完成，文章ID为：{post_id}"

async def clean_old_feeds_task(ctx):
    # 定义清理旧 feed 流的任务
    cutoff = time.time() - 60 * 60 * 24 * 30  # 30天前
    cursor = 0
    while True:
        cursor, keys = await redis_client.scan(cursor=cursor, match="feed:*", count=100)
        for key in keys:
            await redis_client.zremrangebyscore(key, 0, cutoff)
        if cursor == 0:
            break
    return "旧 feed 流清理完成"