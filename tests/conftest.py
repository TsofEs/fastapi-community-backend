import pytest, pytest_asyncio
from unittest.mock import AsyncMock, MagicMock
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.database import Base

TEST_DATABASE_URL = "postgresql+asyncpg://test_user:123111@localhost:5432/test_db"

# ====== 1.测试配置 =======
@pytest.fixture
def test_settings():
    return settings

# ====== 2.测试数据库 fixture =======
# mock 数据库会话
@pytest.fixture
def mock_db():
    """创建一个模拟的数据库会话"""
    db = AsyncMock()
    db.execute = AsyncMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()
    db.add = AsyncMock()
    return db

@pytest_asyncio.fixture(scope="session")
async def test_engine():
    """创建一个测试数据库引擎"""
    engine = create_async_engine(TEST_DATABASE_URL, echo=False)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()

@pytest_asyncio.fixture
async def db_session(test_engine):
    """创建一个数据库会话"""
    async_session = sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    async with async_session() as session:
        yield session
        await session.rollback() # 测试后回滚

# ====== 3.Redis Mock ======
@pytest.fixture
def mock_redis():
    """模拟 Redis 客户端"""
    redis_client = AsyncMock()
    redis_client.get = AsyncMock()
    redis_client.set = AsyncMock()
    redis_client.delete = AsyncMock()
    redis_client.sismember = AsyncMock()
    redis_client.sadd = AsyncMock()
    redis_client.zadd = AsyncMock()
    redis_client.zrevrange = AsyncMock()
    return redis_client

# ====== 4.通用 Mock 对象 ======
@pytest.fixture
def mock_current_user():
    """模拟当前登录用户"""
    return MagicMock(
        id=1,
        user_name="test",
        email="test@example.com",
        mobile_number="12345678901",
        role="member",
        status="active",
        avatar_key="avatar.png",
        created_at=1,
        followers_count=0,
        followings_count=0,
        posts_count=0,
        bookmarks_count=0,
    )

# ====== 5.服务实例 ======


@pytest.fixture
def post_service():
    """帖子服务实例"""
    from app.services.post_service import PostService
    return PostService()