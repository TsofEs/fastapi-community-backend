from sqlalchemy.orm import sessionmaker, declarative_base
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from app.core import config

# 创建异步引擎
engine = create_async_engine(
    config.settings.postgres_url,
    echo=config.settings.db_echo,
    future=True,
    pool_pre_ping=config.settings.db_pool_pre_ping,
    pool_size=config.settings.db_pool_size,
    max_overflow=config.settings.db_max_overflow,
)

# 创建异步会话工厂
AsyncSessionLocal = sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

Base = declarative_base()

# 依赖注入函数
async def get_db():
    async with AsyncSessionLocal() as session:
        yield session