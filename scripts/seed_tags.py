import asyncio
from sqlalchemy import select
from app.core.database import AsyncSessionLocal
from app.models.tag import Tag

DEFAULT_TAGS = [
    "Python", "FastAPI", "SQLAlchemy", "数据库",
    "Redis", "前端", "Docker", "AI", "闲聊"
]

async def seed_tags():
    async with AsyncSessionLocal() as db:
        for name in DEFAULT_TAGS:
            # 检查是否已存在，避免重复插入
            result = await db.execute(select(Tag).where(Tag.name == name))
            if result.scalar_one_or_none() is None:
                db.add(Tag(name=name))
        await db.commit()
        print(f"已初始化 {len(DEFAULT_TAGS)} 个标签")

if __name__ == "__main__":
    asyncio.run(seed_tags())