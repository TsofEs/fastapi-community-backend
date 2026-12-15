from enum import Enum
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime, timezone

from app.models.message import MessageStatus
from app.repositories.notif_repo import NotifRepository
from app.schemas.notif_schema import NotificationInfo, NotificationList
from app.core.redis_client import redis_client

class ActionType(str, Enum):
    """通知操作类型"""

    POST_LIKE = "post_like"
    COMMENT_LIKE = "comment_like"
    POST_COMMENT = "post_comment"
    COMMENT_REPLY = "comment_reply"
    FOLLOW = "follow"
    ESSENCE = "essence"
    PIN = "pin"
    POST_DELETE = "post_delete"
    POST_RESTORE = "post_restore"
    COMMENT_HIDE = "comment_hide"
    GRANT_ADMIN = "grant_admin"
    REMOVE_ADMIN = "remove_admin"
    BAN_ACCOUNT = "ban_account"
    UNBAN_ACCOUNT = "unban_account"

class NotifService:
    # 初始化
    def __init__(self, notif_repo: NotifRepository ):
        self.notif_repo = notif_repo

    # arq 任务流程：创建通知
    async def create_notification(self, db: AsyncSession, action_type: ActionType, actor_id: int, receiver_id: int, source_id: int | None, target_id: int, detail: str | None, unique_key):
        # 1. 任务去重，利用 redis nx 定时锁检查该业务事件是否已处理
        fingerprint = f"notify:dedup:{unique_key}"
        if await redis_client.set(fingerprint, "1", nx=True, ex=300):
            # 2. 生成通知字段
            create_data = {
                "action_type": action_type,
                "actor_ids": [actor_id],
                "receiver_id": receiver_id,
                "source_id": source_id,
                "target_id": target_id,
            }
            # 根据操作类型不同，生成不同的内容格式
            content_map = {
                ActionType.POST_LIKE: f"用户{actor_id}点赞了你的文章。",
                ActionType.COMMENT_LIKE: f"用户{actor_id}点赞了你的评论。",
                ActionType.POST_COMMENT: f"用户{actor_id}评论了你的文章。",
                ActionType.COMMENT_REPLY: f"用户{actor_id}回复了你的评论。",
                ActionType.FOLLOW: f"用户{actor_id}关注了你。",
                ActionType.ESSENCE: f"你的文章被管理员{actor_id}设为精华。",
                ActionType.PIN: f"你的文章被管理员{actor_id}置顶。",
                ActionType.POST_DELETE: f"你的文章被管理员{actor_id}删除。",
                ActionType.POST_RESTORE: f"你的文章被管理员{actor_id}恢复。",
                ActionType.COMMENT_HIDE: f"你的评论被管理员{actor_id}隐藏。",
                ActionType.GRANT_ADMIN: f"管理员{actor_id}授予了你管理员权限。",
                ActionType.REMOVE_ADMIN: f"管理员{actor_id}撤销了你的管理员权限。",
                ActionType.BAN_ACCOUNT: f"管理员{actor_id}封禁了你的账号，封禁原因：{detail}。",
                ActionType.UNBAN_ACCOUNT: f"管理员{actor_id}解封了你的账号，解禁原因：{detail}。"
            }
            create_data["content"] = content_map[action_type]

            # 3. 聚合类通知：点赞、关注
            if action_type in (ActionType.POST_LIKE, ActionType.COMMENT_LIKE, ActionType.FOLLOW):
                # 检查是否存在可聚合的通知
                aggr_notif_draft = await self.notif_repo.get_aggregate_notification(db, action_type, receiver_id, target_id)
                if not aggr_notif_draft:
                    # 创建聚合通知
                    await self.notif_repo.create_notification(db, create_data)
                else:
                    # 更新聚合通知
                    aggr_notif_draft.actions_count += 1
                    if aggr_notif_draft.actions_count <= 30:
                        aggr_notif_draft.actor_ids.append(actor_id)
                    # 组建内容字段
                    if action_type == ActionType.POST_LIKE:
                        aggr_notif_draft.content = f"{aggr_notif_draft.actor_ids}等{aggr_notif_draft.actions_count}名用户点赞了你的文章。"
                    elif action_type == ActionType.COMMENT_LIKE:
                        aggr_notif_draft.content = f"{aggr_notif_draft.actor_ids}等{aggr_notif_draft.actions_count}名用户点赞了你的评论。"
                    elif action_type == ActionType.FOLLOW:
                        aggr_notif_draft.content = f"{aggr_notif_draft.actor_ids}等{aggr_notif_draft.actions_count}名用户关注了你。"
                    aggr_notif_draft.last_updated_at = datetime.now(timezone.utc)

            # 4. 非聚合类通知：评论、回复
            else:
                create_data["status"] = MessageStatus.PUBLISHED
                await self.notif_repo.create_notification(db, create_data)
        await db.commit()

    # 获取通知列表
    async def get_notifications(self, db: AsyncSession, user_id: int, page: int, limit: int):
        skip = (page - 1) * limit
        # 先对数据库中聚合类通知结束聚合
        await self.notif_repo.end_notif_aggregation(db, user_id)
        await db.commit()
        # 再获取通知列表页及总数
        notification_list, total = await self.notif_repo.get_notifications(db, user_id, skip, limit)
        notifs_info = [NotificationInfo.model_validate(notification) for notification in notification_list]
        return NotificationList(total=total, notifications=notifs_info)

    # 获取未读通知列表
    async def get_notifications_unread(self, db: AsyncSession, user_id: int, page: int, limit: int):
        skip = (page - 1) * limit
        # 先对数据库中聚合类通知结束聚合
        await self.notif_repo.end_notif_aggregation(db, user_id)
        await db.commit()
        # 再获取通知列表页及总数
        notification_list, total = await self.notif_repo.get_notifications_unread(db, user_id, skip, limit)
        notifs_info = [NotificationInfo.model_validate(notification) for notification in notification_list]
        return NotificationList(total=total, notifications=notifs_info)

    # 标记单条通知为已读
    async def mark_notification_as_read(self, db: AsyncSession, user_id: int, notif_id: int):
        await self.notif_repo.mark_notification_as_read(db, user_id, notif_id)
        await db.commit()

    # 标记所有通知为已读
    async def mark_all_notifications_as_read(self, db: AsyncSession, user_id: int):
        await self.notif_repo.mark_all_notifications_as_read(db, user_id)
        await db.commit()

    # 删除单条通知
    async def delete_notification(self, db: AsyncSession, user_id: int, notif_id: int):
        await self.notif_repo.delete_notification(db, user_id, notif_id)
        await db.commit()

    # 删除所有通知
    async def delete_all_notifications(self, db: AsyncSession, user_id: int):
        await self.notif_repo.delete_all_notifications(db, user_id)
        await db.commit()