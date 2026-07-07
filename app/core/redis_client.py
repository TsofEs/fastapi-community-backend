from redis.asyncio import redis
from app.core import config

# 创建 Redis 连接池
pool = redis.ConnectionPool.from_url(
    config.settings.redis_url,
    decode_responses=True,
    max_connections=config.settings.redis_max_connections,
)

# 创建 Redis 客户端
redis_client = redis.Redis(connection_pool=pool)