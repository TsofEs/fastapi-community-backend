from fastapi import APIRouter, Depends, status
from fastapi.params import Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.schemas.notif_schema import NotificationList
from app.repositories.notif_repo import NotifRepository
from app.services.notif_service import NotifService

router = APIRouter(prefix="/messages", tags=["messages"])

notif_service = NotifService(notif_repo=NotifRepository())

# 查看通知列表
@router.get("/notifications", response_model=NotificationList)
async def get_notifications(
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, description="每页最大通知数"),
    current_user: User = Depends(get_current_user), 
    db: AsyncSession = Depends(get_db)
):
    return await notif_service.get_notifications(db, current_user.id, page, page_size)

# 查看未读通知列表
@router.get("/notifications/unread")
async def get_notifications_unread(
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, description="每页最大通知数"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
    ):
    return await notif_service.get_notifications_unread(db, current_user.id, page, page_size)

# 已读单条通知
@router.patch("/notifications/{notif_id}/read")
async def mark_notification_as_read(notif_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await notif_service.mark_notification_as_read(db, current_user.id, notif_id)
    return {"message": "标记已读成功"}

# 已读所有通知
@router.patch("/notifications/read-all")
async def mark_all_notifications_as_read(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await notif_service.mark_all_notifications_as_read(db, current_user.id)
    return {"message": "标记所有通知已读成功"}

# 删除单条通知
@router.delete("/notifications/{notif_id}")
async def delete_notification(notif_id: int, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await notif_service.delete_notification(db, current_user.id, notif_id)
    return {"message": "删除通知成功"}

# 删除所有通知
@router.delete("/notifications")
async def delete_all_notifications(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await notif_service.delete_all_notifications(db, current_user.id)
    return {"message": "删除所有通知成功"}

