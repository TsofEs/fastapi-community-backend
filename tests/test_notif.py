import uuid
import pytest
import pytest_asyncio
from sqlalchemy import select
from httpx import AsyncClient

from app.services.notif_service import NotifService, ActionType
from app.repositories.notif_repo import NotifRepository
from app.models.message import Message, MessageStatus


async def _create(db, action, actor_id, receiver_id, target_id, key=None, detail=None):
    await NotifService(NotifRepository()).create_notification(
        db, action, actor_id, receiver_id, None, target_id, detail,
        key or f"test:{uuid.uuid4().hex}",
    )


@pytest.mark.asyncio(loop_scope="session")
async def test_like_notification_aggregates(db_session, create_user_token):
    _, receiver = await create_user_token("member")
    _, actor1 = await create_user_token("member")
    _, actor2 = await create_user_token("member")
    target = 3001  # target_id 无外键，可用任意值
    await _create(db_session, ActionType.POST_LIKE.value, actor1, receiver, target)
    await _create(db_session, ActionType.POST_LIKE.value, actor2, receiver, target)

    rows = (await db_session.execute(
        select(Message).where(Message.receiver_id == receiver)
    )).scalars().all()
    assert len(rows) == 1
    msg = rows[0]
    assert msg.actions_count == 2
    assert msg.actor_ids == [actor1, actor2]
    assert "2名用户" in msg.content
    assert msg.status == MessageStatus.DRAFT


@pytest.mark.asyncio(loop_scope="session")
async def test_non_aggregate_notifications_published(db_session, create_user_token):
    _, receiver = await create_user_token("member")
    _, actor = await create_user_token("member")
    cases = [
        (ActionType.POST_COMMENT.value, "评论了你的文章"),
        (ActionType.COMMENT_REPLY.value, "回复了你的评论"),
        (ActionType.ESSENCE.value, "设为精华"),
        (ActionType.PIN.value, "置顶"),
        (ActionType.POST_DELETE.value, "删除"),
        (ActionType.POST_RESTORE.value, "恢复"),
        (ActionType.COMMENT_HIDE.value, "隐藏"),
        (ActionType.GRANT_ADMIN.value, "管理员权限"),
        (ActionType.REMOVE_ADMIN.value, "撤销"),
        (ActionType.BAN_ACCOUNT.value, "封禁"),
        (ActionType.UNBAN_ACCOUNT.value, "解封"),
    ]
    for idx, (action, fragment) in enumerate(cases):
        await _create(db_session, action, actor, receiver, 7000 + idx, detail="测试原因")
        msg = (await db_session.execute(
            select(Message).where(
                Message.receiver_id == receiver,
                Message.action_type == action,
            )
        )).scalar_one()
        assert msg.status == MessageStatus.PUBLISHED
        assert fragment in msg.content


@pytest.mark.asyncio(loop_scope="session")
async def test_dedup_same_key(db_session, create_user_token):
    _, receiver = await create_user_token("member")
    _, actor = await create_user_token("member")
    key = f"dup:{uuid.uuid4().hex}"
    await _create(db_session, ActionType.POST_COMMENT.value, actor, receiver, 3, key=key)
    await _create(db_session, ActionType.POST_COMMENT.value, actor, receiver, 3, key=key)
    rows = (await db_session.execute(
        select(Message).where(Message.receiver_id == receiver)
    )).scalars().all()
    assert len(rows) == 1


# 接口测试
@pytest.mark.asyncio(loop_scope="session")
async def test_notification_list_and_read(client: AsyncClient, db_session, auth_token):
    # 构造已发布通知（先通过 /auth/me 取当前用户 id）
    me = (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {auth_token}"})).json()[0]
    db_session.add(Message(
        action_type="post_like", actor_ids=[1], receiver_id=me["id"],
        target_id=1, content="用户1点赞了你的文章。", status=MessageStatus.PUBLISHED,
    ))
    await db_session.commit()

    headers = {"Authorization": f"Bearer {auth_token}"}
    resp = await client.get("/api/v1/messages/notifications", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] >= 1
    assert len(data["notifications"]) >= 1          # 字段名必须是 notifications

    notif_id = data["notifications"][0]["id"]
    read = await client.patch(f"/api/v1/messages/notifications/{notif_id}/read", headers=headers)
    assert read.status_code == 200

    unread = await client.get("/api/v1/messages/notifications/unread", headers=headers)
    assert unread.status_code == 200
    assert all(n["is_read"] is False for n in unread.json()["notifications"])



#触发链路：
@pytest.mark.asyncio(loop_scope="session")
async def test_like_enqueues_notification(client, create_auth_token, mock_arq_pool):
    author_token = await create_auth_token()
    liker_token = await create_auth_token()
    author = (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {author_token}"})).json()[0]
    liker = (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {liker_token}"})).json()[0]

    post = await client.post("/api/v1/posts/", json={
        "title": "notif-like", "content": "content",
        "post_status": "published", "post_section": "technology", "tag_names": [],
    }, headers={"Authorization": f"Bearer {author_token}"})
    post_id = post.json()["id"]

    resp = await client.post(
        f"/api/v1/interactions/likes/posts/{post_id}",
        params={"author_id": author["id"]},
        headers={"Authorization": f"Bearer {liker_token}"},
    )
    assert resp.status_code == 200

    args = mock_arq_pool.enqueue_job.await_args.args
    assert args[0] == "create_notification_task"
    assert args[1] == "post_like"
    assert args[2] == liker["id"]
    assert args[3] == author["id"]
    assert args[5] == post_id



#管理员操作触发（需 `create_user_token`）：
@pytest.mark.asyncio(loop_scope="session")
async def test_admin_ops_enqueue_notifications(client, create_auth_token, create_user_token, mock_arq_pool):
    author_token = await create_auth_token()
    post = await client.post("/api/v1/posts/", json={
        "title": "admin-op", "content": "c", "post_status": "published",
        "post_section": "technology", "tag_names": [],
    }, headers={"Authorization": f"Bearer {author_token}"})
    post_id = post.json()["id"]

    admin_token, _ = await create_user_token("admin")
    a_headers = {"Authorization": f"Bearer {admin_token}"}

    # 加精
    r = await client.patch(f"/api/v1/posts/admin/{post_id}/essence", params={"is_essence": True}, headers=a_headers)
    assert r.status_code == 200
    assert mock_arq_pool.enqueue_job.await_args.args[1] == "essence"

    # 置顶
    r = await client.patch(f"/api/v1/posts/admin/{post_id}/pin", params={"is_pinned": True}, headers=a_headers)
    assert r.status_code == 200
    assert mock_arq_pool.enqueue_job.await_args.args[1] == "pin"

    # 删除（detail 是必填 query 参数）
    r = await client.delete(f"/api/v1/posts/admin/{post_id}", params={"detail": "违规"}, headers=a_headers)
    assert r.status_code == 200
    assert mock_arq_pool.enqueue_job.await_args.args[1] == "post_delete"

    # 恢复
    r = await client.put(f"/api/v1/posts/admin/restore/{post_id}", params={"detail": "申诉通过"}, headers=a_headers)
    assert r.status_code == 200
    assert mock_arq_pool.enqueue_job.await_args.args[1] == "post_restore"



#封禁 / 授权：
@pytest.mark.asyncio(loop_scope="session")
async def test_ban_and_grant_admin_enqueue(client, create_user_token, mock_arq_pool):
    admin_token, _ = await create_user_token("admin")
    super_token, _ = await create_user_token("super_admin")
    _, target_id = await create_user_token("member")

    r = await client.patch(
        f"/api/v1/user/admin/users/{target_id}/status",
        params={"to_status": "inactive", "detail": "违规内容"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert r.status_code == 200
    assert mock_arq_pool.enqueue_job.await_args.args[1] == "ban_account"

    r = await client.patch(
        f"/api/v1/user/admin/users/{target_id}/role",
        params={"role": "admin"},
        headers={"Authorization": f"Bearer {super_token}"},
    )
    assert r.status_code == 200
    assert mock_arq_pool.enqueue_job.await_args.args[1] == "grant_admin"

# 去重键串清理
@pytest_asyncio.fixture(autouse=True, loop_scope="session")
async def clean_notif_dedup(redis_client_fixture):
    """避免 300s 去重键串用例"""
    async for key in redis_client_fixture.scan_iter("notify:dedup:*"):
        await redis_client_fixture.delete(key)
    yield