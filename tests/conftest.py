import pytest, pytest_asyncio, uuid, os, jwt
# 使用独立的测试数据库
os.environ["POSTGRES_URL"] = "postgresql+asyncpg://test_user:123111@localhost:5432/test_db"
os.environ["REDIS_URL"] = "redis://localhost:6379/1"
from unittest.mock import AsyncMock, MagicMock
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from sqlalchemy import text, event, update
from httpx import AsyncClient, ASGITransport
from asgi_lifespan import LifespanManager
from datetime import datetime, timedelta, timezone

from app.core.config import settings
from app.core.database import Base
from app.core.database import get_db
from app.api.dependencies import get_cos_client_dep, get_arq_pool
from app.core.redis_client import redis_client
from app.models.user import User, UserRole, AccountStatus
from app.main import app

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

# mock arq 队列
@pytest.fixture
def mock_arq_pool():
    """创建一个模拟的 ARQ 池"""
    mock_pool = AsyncMock()
    mock_pool.enqueue_job = AsyncMock()
    app.dependency_overrides[get_arq_pool] = lambda: mock_pool
    yield mock_pool
    app.dependency_overrides.pop(get_arq_pool, None)

@pytest_asyncio.fixture(scope="session")
async def test_engine():
    """创建一个测试数据库引擎"""
    # 先用超级用户创建扩展    
    super_engine = create_async_engine("postgresql+asyncpg://postgres:123654@localhost:5432/test_db", echo=False)
    async with super_engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS zhparser;"))
        await conn.execute(text("DROP TEXT SEARCH CONFIGURATION IF EXISTS chinese CASCADE;"))
        await conn.execute(text("CREATE TEXT SEARCH CONFIGURATION chinese (PARSER = zhparser);"))
        await conn.execute(text("ALTER TEXT SEARCH CONFIGURATION chinese ADD MAPPING FOR n, v, a, i, e, l WITH simple;"))
    await super_engine.dispose()
    # 测试数据库引擎
    engine = create_async_engine(TEST_DATABASE_URL, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()

@pytest_asyncio.fixture(loop_scope="session")
async def db_session(test_engine):
    #"""#创建一个数据库会话
    async_session = sessionmaker(test_engine, class_=AsyncSession, expire_on_commit=False)
    # 创建一个数据库会话实例
    async with async_session() as session:
        # 在会话上开启一个显式事务
        yield session
        await session.rollback()
        await session.close()
        await test_engine.dispose()

    """
    async with test_engine.connect() as conn:
        # 开启外部事务
        async with conn.begin() as transaction:
            async_session = AsyncSession(
                bind=conn,
                join_transaction_mode="create_savepoint",
                expire_on_commit=False,
            )
            # 将会话绑定到连接
            try:
                yield async_session
            finally:
                # 测试结束，回滚整个外部事务
                await async_session.close()
                await transaction.rollback()
                
    await test_engine.dispose()
        """

# fastapi 客户端
@pytest_asyncio.fixture(loop_scope="session")
async def client(db_session):

    # 定义覆盖函数，返回会话
    async def override_get_db():
        yield db_session

    # 覆盖fastapi应用的依赖
    app.dependency_overrides[get_db] = override_get_db

    # 客户端
    async with LifespanManager(app):
        async with AsyncClient(transport=ASGITransport(app), base_url="http://testserver") as ac:
            yield ac

    #清理覆盖
    app.dependency_overrides.clear()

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

# mock cos 存储服务
@pytest.fixture
def mock_cos_client():
    """模拟 COS 存储服务"""
    mock_cos_client = AsyncMock()
    mock_cos_client.put_object = AsyncMock()
    mock_cos_client.put_object.return_value = {"ETag": "mock-etag"}
    mock_cos_client.get_object = AsyncMock()
    mock_cos_client.delete_object = AsyncMock()
    async def override_get_cos_client():
        return mock_cos_client

    app.dependency_overrides[get_cos_client_dep] = override_get_cos_client
    yield mock_cos_client
    app.dependency_overrides.clear()
    

# ====== 5.服务实例 ======

@pytest.fixture
def user_service():
    """用户服务实例"""
    from app.services.user_service import UserService
    from app.repositories.user_repo import UserRepository
    return UserService(user_repo=UserRepository())

@pytest.fixture
def post_service():
    """帖子服务实例"""
    from app.services.post_service import PostService
    from app.repositories.post_repo import PostRepository
    return PostService(post_repo=PostRepository())

@pytest_asyncio.fixture(loop_scope="session")
async def register_user(client: AsyncClient, mock_arq_pool):
    """注册工厂：发验证码（ARQ mock）-> 从 Redis 取码 -> 注册"""
    async def _register(
        user_name: str | None = None,
        email: str | None = None,
        password: str = "123456",
        code: str | None = None,
        expect_status: int = 200,
        send_code: bool = True,
    ):
        suffix = uuid.uuid4().hex[:8]
        user_name = user_name or f"user_{suffix}"
        email = email or f"{user_name}@example.com"
        if send_code:
            send_resp = await client.post("/api/v1/auth/send-code", params={"email": email})
            assert send_resp.status_code == 200, send_resp.text
        if code is None:
            raw = await redis_client.get(f"email_verification_code:{email}")
            assert raw is not None, "验证码未写入 Redis"
            code = raw
        payload = {
            "user_name": user_name,
            "email": email,
            "password": password,
            "verification_code": code,
        }
        resp = await client.post("/api/v1/auth/register", json=payload)
        assert resp.status_code == expect_status, resp.text
        return resp, payload
    return _register


# token 获取工具
@pytest_asyncio.fixture(loop_scope="session")
async def auth_token(client: AsyncClient, register_user):
    """获取测试用户登录的 token"""
    #user_name = f"test_{uuid.uuid4().hex[:8]}"
    #email = f"{user_name}@example.com"
    #password = "123456"
    #await client.post("/api/v1/auth/register", json={"user_name": user_name, "email": email, "password": password})
    #response = await client.post("/api/v1/auth/login", data={"username": email, "password": password})
    _, payload = await register_user()
    resp = await client.post(
        "/api/v1/auth/login",
        data={"username": payload["email"], "password": payload["password"]},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]

# token 工厂函数
@pytest_asyncio.fixture(loop_scope="session")
async def create_auth_token(client: AsyncClient, register_user):
    """工厂fixture，用于创建 token"""
    async def _create_auth_token():
        #user_name = f"test_{uuid.uuid4().hex[:8]}"
        #email = f"{user_name}@example.com"
        #password = "123456"
        #await client.post("/api/v1/auth/register", json={"user_name": user_name, "email": email, "password": password})
        #response = await client.post("/api/v1/auth/login", data={"username": email, "password": password})
        #return response.json()["access_token"]
        _, payload = await register_user()
        resp = await client.post(
            "/api/v1/auth/login",
            data={"username": payload["email"], "password": payload["password"]},
        )
        assert resp.status_code == 200, resp.text
        return resp.json()["access_token"]
    return _create_auth_token

@pytest_asyncio.fixture(loop_scope="session")
async def create_user_token(db_session, client: AsyncClient, register_user):
    """注册用户并改角色/状态，返回 (token, user_id)"""
    async def _create(role: str = "member", status: str = "active"):
        resp, payload = await register_user()
        user_id = resp.json()["id"]
        await db_session.execute(
            update(User)
            .where(User.id == user_id)
            .values(role=UserRole(role), status=AccountStatus(status))
        )
        await db_session.commit()
        login = await client.post(
            "/api/v1/auth/login",
            data={"username": payload["email"], "password": payload["password"]},
        )
        assert login.status_code == 200, login.text
        return login.json()["access_token"], user_id
    return _create

@pytest.fixture
def expired_auth_token(test_settings):
    """获取测试用户登录的过期 token"""
    payload = {
        "sub": "1",
        "exp": datetime.now(timezone.utc) - timedelta(seconds=1),
        "iat": datetime.now(timezone.utc),
        "jti": str(uuid.uuid4()),
        "token_version": 0
    }
    return jwt.encode(payload, test_settings.secret_key, algorithm=test_settings.algorithm)

@pytest_asyncio.fixture(scope="session", autouse=True)
async def set_test_redis():
    """每次测试后清理 Redis"""

    yield
    await redis_client.flushdb()

@pytest.fixture
def redis_client_fixture():
    """Redis 测试客户端(已在confest顶部指向db=1)"""
    return redis_client
