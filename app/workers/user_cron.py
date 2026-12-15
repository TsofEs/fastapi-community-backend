from app.core.database import AsyncSessionLocal
from app.repositories.user_repo import UserRepository
from app.services.user_service import UserService

async def recalc_users_posts_count_task(ctx):
    user_service = UserService(user_repo=UserRepository())
    async with AsyncSessionLocal() as db:
        await user_service.recalc_users_posts_count(db)

async def recalc_users_bookmarks_count_task(ctx):
    user_service = UserService(user_repo=UserRepository())
    async with AsyncSessionLocal() as db:
        await user_service.recalc_users_bookmarks_count(db)

async def recalc_users_followers_count_task(ctx):
    user_service = UserService(user_repo=UserRepository())
    async with AsyncSessionLocal() as db:
        await user_service.recalc_users_followers_count(db)

async def recalc_users_followings_count_task(ctx):
    user_service = UserService(user_repo=UserRepository())
    async with AsyncSessionLocal() as db:
        await user_service.recalc_users_followings_count(db)