

from app.core.database import AsyncSessionLocal
from app.repositories.notif_repo import NotifRepository
from app.services.notif_service import NotifService, ActionType


async def create_notification_task(
        ctx, 
        action_type: ActionType, 
        actor_id: int, 
        receiver_id: int, 
        source_id: int,
        target_id: int, 
        detail: str,
        unique_key: str
):
    notif_service = NotifService(notif_repo=NotifRepository())
    async with AsyncSessionLocal() as db:
        await notif_service.create_notification(
            db=db,
            action_type=action_type,
            actor_id=actor_id,
            receiver_id=receiver_id,
            source_id=source_id,
            target_id=target_id,
            detail=detail,
            unique_key=unique_key
        )
