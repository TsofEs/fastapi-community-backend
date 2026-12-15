import sys
from pathlib import Path
# 将项目根目录加入 Python 路径
sys.path.insert(0, str(Path(__file__).parent.parent))

import asyncio
import getpass
from sqlalchemy import select

from app.core.security import hash_password
from app.core.database import AsyncSessionLocal
from app.models.user import User, UserRole, AccountStatus
from app.models.tag import Tag

from app.repositories.hot_repo import HotRepository
from app.services.hot_service import HotService

DEFAULT_TAGS = [
    "Python", "FastAPI", "SQLAlchemy", "数据库",
    "Redis", "前端", "Docker", "AI", "闲聊"
]

async def init_hot_ranking():
    """冷启动热门榜：仅当 ZSET 为空时全量重建，避免重复执行时重复计算"""
    hot_repo = HotRepository()
    if await hot_repo.get_hot_size() > 0:
        print("热门榜已有数据，跳过冷启动")
        return
    async with AsyncSessionLocal() as db:
        total = await HotService(hot_repo).rebuild_all_hot_posts(db)
    print(f"热门榜冷启动完成：{total} 篇")

async def init():
    # 1. 初始化默认标签
    async with AsyncSessionLocal() as db:
        for name in DEFAULT_TAGS:
            # 检查是否已存在，避免重复插入
            result = await db.execute(select(Tag).where(Tag.name == name))
            if result.scalar_one_or_none() is None:
                db.add(Tag(name=name))
        await db.commit()
        print(f"已初始化 {len(DEFAULT_TAGS)} 个标签")

    await init_hot_ranking()

    # 2. 创建超级管理员（交互式输入密码）
    email = input("请输入超级管理员邮箱：")
    password = getpass.getpass("请输入超级管理员密码：")

    async with AsyncSessionLocal() as db:
        result = await db.execute(select(User).where(User.email == email))
        if result.scalar_one_or_none():
            print(f"用户 {email} 已存在，跳过创建")
            return
        super_admin = User(
            email=email,
            user_name="super_admin",
            hashed_password=hash_password(password),
            role=UserRole.SUPER_ADMIN,
            status=AccountStatus.ACTIVE
        )
        db.add(super_admin)
        await db.commit()
        print(f"已创建超级管理员：{super_admin.email}")

if __name__ == "__main__":
    asyncio.run(init())