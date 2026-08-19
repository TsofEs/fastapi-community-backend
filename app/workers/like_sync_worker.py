from arq.connections import RedisSettings

import asyncio
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import AsyncSessionLocal
from app.services.interaction_service import InteractionService
from app.repositories.interaction_repo import InteractionRepository
from app.services.feed_service import FeedService
from app.repositories.feed_repo import FeedRepository
from app.core.config import settings

async def sync_worker(redis_client):
    stream_key = "post_likes"
    group_name = "db_sync_group"
    consumer_name = "worker_1"

    try:
        await redis_client.xgroup_create(stream_key, group_name, id="0", mkstream=True)
    except Exception as e:
        if "BUSYGROUP" in str(e):
            pass
    
    while True:
        results = await redis_client.xreadgroup(
            groupname=group_name,
            consumername=consumer_name,
            streams={stream_key: ">"},
            count=10,
            block=2000
        )
        if not results:
            # 没有消息，等待 1 秒，避免频繁查询
            await asyncio.sleep(1)
        for _, messages in results:
            for msg_id, msg_data in messages:
                try:
                    # 解析消息
                    post_id = int(msg_data['post_id'])
                    user_id = int(msg_data['user_id'])
                    action = msg_data['action']
                    print(f"处理消息前ID： {msg_id}")

                    # 数据库操作
                    service = InteractionService(interaction_repo=InteractionRepository())
                    async with AsyncSessionLocal() as db:
                        await service.update_db_post_like(db, post_id, user_id, action)

                    # 确认消息
                    await redis_client.xack(stream_key, group_name, msg_id)
                except Exception as e:
                    print(f"处理消息失败： {msg_id}: {e}")

# 定义 feed 流后台推送任务
async def push_feed_task(ctx, post_id: int, author_id: int, timestamp: int):
    feed_service = FeedService(feed_repo=FeedRepository())
    async with AsyncSessionLocal() as db:
        await feed_service.push_to_feed(db, post_id, author_id, timestamp)
    print("调用了push_feed_task.")
    return f"Feed 流推送完成，文章ID为：{post_id}"

class WorkerSettings:
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
    functions = [push_feed_task]
    max_jobs = 10
    job_timeout = 60