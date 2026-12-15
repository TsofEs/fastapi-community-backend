
from app.core.config import settings
from app.core.redis_client import redis_client

async def safe_batch_delete(pattern: int, batch: int = 1000):
    """
    安全地渐进式遍历并批量删除匹配的 Key
    :param pattern: 匹配模式
    :param batch: 每次删除的 Key 数量
    :return: 删除的 Key 数量
    """
    cursor = 0
    total_deleted = 0

    while True:
        # 1. 渐进式扫描匹配的 Key
        cursor, keys = await redis_client.scan(cursor=cursor, match=pattern, count=batch)
        if keys:
            deleted_count = await redis_client.unlink(*keys)
            total_deleted += deleted_count
        if cursor == 0:
            break

    return total_deleted

async def mark_post_hot_dirty(post_id: int, ttl: int | None = None) -> None:
    """
    标记帖子热度待重算。
    每次互动都会刷新 TTL，保证脏标记至少保留1日。
    """
    key = f"{settings.hot_dirty_prefix}{post_id}"
    await redis_client.set(key, "1", ex=ttl or settings.hot_dirty_ttl_seconds)