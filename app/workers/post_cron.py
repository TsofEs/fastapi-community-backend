from app.core.database import AsyncSessionLocal
from app.core.redis_client import redis_client
from sqlalchemy import update
from app.models.post import Post
from app.services.post_service import POST_VIEW_DELTA_KEY_PREFIX

async def sync_view_counts(ctx):
    # 1. 取出所有待刷回的 post_id
    dirty_ids = await redis_client.smembers("post:view:dirty")
    if not dirty_ids:
        return

    # 2. pipeline 批量读取 delta
    pipe = redis_client.pipeline()
    for pid in dirty_ids:
        pipe.get(f"{POST_VIEW_DELTA_KEY_PREFIX}:{pid}")
    deltas = await pipe.execute()

    # 3. 批量更新数据库（用 CASE WHEN 或逐条更新，视数据量而定）
    async with AsyncSessionLocal() as db:
        async with db.begin():
            for pid, delta in zip(dirty_ids, deltas):
                if delta and int(delta) > 0:
                    await db.execute(
                        update(Post)
                        .where(Post.id == int(pid))
                        .values(views_count=Post.views_count + int(delta))
                    )
        # 4. 清理 Redis（先删 delta，再删 dirty 标记）
        pipe = redis_client.pipeline()
        for pid in dirty_ids:
            pipe.delete(f"{POST_VIEW_DELTA_KEY_PREFIX}:{pid}")
        pipe.delete("post:view:dirty")
        await pipe.execute()