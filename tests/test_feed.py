import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.models.user import User
from app.models.post import Post
from app.models.association import user_follows
from app.workers.like_sync_worker import push_feed_task
from app.core.security import hash_password

@pytest.mark.asyncio(loop_scope="session")
async def test_feed(client: AsyncClient, create_auth_token, mock_arq_pool):
    """测试 feed 流"""
    #1. 创建用户
    author_token = await create_auth_token()
    user_token = await create_auth_token()

    author_res = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {author_token}"})
    author_id = author_res.json()[0]["id"]



    #2. 关注作者
    follow_res = await client.post(
        f"/api/v1/interactions/follow/{author_id}",
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert follow_res.status_code == 200
    assert follow_res.json()["user_is_followed"] == True


    #3. 创建文章
    post_create_res = await client.post(
        "/api/v1/posts/",
        json={
            "title": "测试文章",
            "content": "测试文章内容",
            "post_status": "published",
        },
        headers={"Authorization": f"Bearer {author_token}"}
    )
    assert post_create_res.status_code == 201
    mock_arq_pool.enqueue_job.assert_called_once()

@pytest.mark.asyncio(loop_scope="session")
async def test_push_feed_task_writes_redis(redis_client_fixture):
    # 1. 准备数据：用独立会话创建用户、粉丝、帖子，并提交
    async with AsyncSessionLocal() as db:
        author = User(user_name="author", email="a@example.com", hashed_password=hash_password("passworda"))
        follower = User(user_name="follower", email="f@example.com", hashed_password=hash_password("passwordf"))
        db.add_all([author, follower])
        await db.commit()

        # 建立关注关系
        await db.execute(user_follows.insert().values(
            follower_id=follower.id, following_id=author.id
        ))

        # 创建帖子
        post = Post(title="测试", content="内容", author_id=author.id)
        db.add(post)
        await db.commit()
        post_id = post.id
        author_id = author.id
        follower_id = follower.id
        created_at = post.created_at

    # 2. 调用 Worker 核心逻辑（不是整个 while True 循环）
    await push_feed_task(None, post_id, author_id, created_at)

    # 3. 验证 Redis ZSET 是否写入
    feed_key = f"feed:{follower_id}"
    post_ids = await redis_client_fixture.zrevrange(feed_key, 0, -1)
    assert str(post_id) in [pid.decode() if isinstance(pid, bytes) else pid for pid in post_ids]

