from app.core.database import AsyncSessionLocal
from app.services.user_service import UserService
from app.repositories.user_repo import UserRepository
async def batch_delete_user_follow_task(
        ctx,
        user_id: int,
        batch_size: int = 1000
):
    user_service = UserService(user_repo=UserRepository())
    async with AsyncSessionLocal() as db:
        await user_service.batch_delete_user_follow(db, user_id, batch_size)