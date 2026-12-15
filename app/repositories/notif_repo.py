from sqlalchemy import select, update, func
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime, timezone, timedelta

from app.models.message import Message, MessageType, MessageStatus

class NotifRepository:
    # 创建通知
    async def create_notification(self, db: AsyncSession, create_data: dict) -> Message:
        notif = Message(**create_data)
        db.add(notif)
        await db.flush()
    #
    async def get_aggregate_notification(self, db: AsyncSession,action_type: int, receiver_id: int, target_id: int) -> Message | None:
        stmt = (
            select(Message)
            .where(
                Message.action_type == action_type,
                Message.receiver_id == receiver_id,
                Message.target_id == target_id,
                Message.type == MessageType.NOTIFICATION,
                Message.status == MessageStatus.DRAFT,
                Message.last_updated_at > datetime.now(timezone.utc) - timedelta(hours=1),  # 聚合通知有效期为最近1小时内
            ).with_for_update()
        )
        result = await db.execute(stmt)
        return result.scalars().first()



    # 对聚合类通知结束聚合
    async def end_notif_aggregation(self, db: AsyncSession, user_id: int):
        await db.execute(
            update(Message)
            .where(
                Message.receiver_id == user_id,
                Message.type == MessageType.NOTIFICATION,
                Message.status == MessageStatus.DRAFT,
            )
            .values(status=MessageStatus.PUBLISHED)
        )
        await db.flush()

    # 获取所有通知列表
    async def get_notifications(self, db: AsyncSession, user_id: int, skip: int, limit: int):
        stmt = (
            select(Message)
            .where(
                Message.receiver_id == user_id,
                Message.type == MessageType.NOTIFICATION,
                Message.deleted_at.is_(None),
                Message.status == MessageStatus.PUBLISHED,
            ).order_by(Message.last_updated_at.desc())
        )
        count_stmt = (select(func.count()).select_from(stmt.subquery()))
        result = await db.execute(stmt.offset(skip).limit(limit))
        count_result = await db.execute(count_stmt)
        return result.scalars().all(), count_result.scalar()

    # 获取未读通知列表
    async def get_notifications_unread(self, db: AsyncSession, user_id: int, skip: int, limit: int):
        stmt = (
            select(Message)
            .where(
                Message.receiver_id == user_id,
                Message.type == MessageType.NOTIFICATION,
                Message.deleted_at.is_(None),
                Message.status == MessageStatus.PUBLISHED,
                Message.is_read == False,
            ).order_by(Message.last_updated_at.desc())
        )
        count_stmt = (select(func.count()).select_from(stmt.subquery()))
        result = await db.execute(stmt.offset(skip).limit(limit))
        count_result = await db.execute(count_stmt)
        return result.scalars().all(), count_result.scalar()

    # 标记单条通知为已读
    async def mark_notification_as_read(self, db: AsyncSession, user_id: int, notif_id: int):
        await db.execute(
            update(Message)
            .where(
                Message.receiver_id == user_id,
                Message.id == notif_id,
                Message.type == MessageType.NOTIFICATION,
                Message.status == MessageStatus.PUBLISHED,
            )
            .values(
                is_read=True,
                read_at=datetime.now(timezone.utc),
            )
        )
        await db.flush()

    # 标记所有通知为已读
    async def mark_all_notifications_as_read(self, db: AsyncSession, user_id: int):
        await db.execute(
            update(Message)
            .where(
                Message.receiver_id == user_id,
                Message.type == MessageType.NOTIFICATION,
                Message.status == MessageStatus.PUBLISHED,
            )
            .values(
                is_read=True,
                read_at=datetime.now(timezone.utc),
            )
        )
        await db.flush()

    # 删除单条通知
    async def delete_notification(self, db: AsyncSession, user_id: int, notif_id: int):
        await db.execute(
            update(Message)
            .where(
                Message.receiver_id == user_id,
                Message.id == notif_id,
                Message.type == MessageType.NOTIFICATION,
                Message.status == MessageStatus.PUBLISHED,
            )
            .values(
                deleted_at=datetime.now(timezone.utc),
            )
        )
        await db.flush()

    # 删除所有通知
    async def delete_all_notifications(self, db: AsyncSession, user_id: int):
        await db.execute(
            update(Message)
            .where(
                Message.receiver_id == user_id,
                Message.type == MessageType.NOTIFICATION,
                Message.status == MessageStatus.PUBLISHED,
            )
            .values(
                deleted_at=datetime.now(timezone.utc),
            )
        )
        await db.flush()