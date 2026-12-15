from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import pytest
import pytest_asyncio
from sqlalchemy import update, select
from httpx import AsyncClient

from app.models.post import Post
from app.repositories.hot_repo import HotRepository, post_id_to_member
from app.services.hot_service import HotService
from app.workers.hot_worker import recalc_hot_posts_task
from app.services.hot_service import calc_heat


def _post(**kwargs):
    base = dict(comments_count=0, bookmarked_count=0, likes_count=0, views_count=0)
    base.update(kwargs)
    return SimpleNamespace(**base)


@pytest.mark.asyncio(loop_scope="session")
async def test_heat_weight_order():
    now = datetime.now(timezone.utc)
    comment = calc_heat(_post(comments_count=1, created_at=now), now)
    bookmark = calc_heat(_post(bookmarked_count=1, created_at=now), now)
    like = calc_heat(_post(likes_count=1, created_at=now), now)
    view = calc_heat(_post(views_count=1, created_at=now), now)
    assert comment > bookmark > like > view


@pytest.mark.asyncio(loop_scope="session")
async def test_heat_decay():
    now = datetime.now(timezone.utc)
    fresh = calc_heat(_post(comments_count=10, created_at=now), now)
    half = calc_heat(_post(comments_count=10, created_at=now - timedelta(hours=72)), now)
    assert half == pytest.approx(fresh / 2, rel=1e-6)


# 增量重算与 worker
@pytest.mark.asyncio(loop_scope="session")
async def test_recalc_only_dirty(client: AsyncClient, auth_token, db_session, redis_client_fixture):
    headers = {"Authorization": f"Bearer {auth_token}"}
    ids = []
    for i in range(2):
        resp = await client.post("/api/v1/posts/", json={
            "title": f"hot-{i}", "content": "c", "post_status": "published",
            "post_section": "technology", "tag_names": [],
        }, headers=headers)
        ids.append(resp.json()["id"])

    # 给第一篇造互动数据
    await db_session.execute(
        update(Post).where(Post.id == ids[0]).values(comments_count=10, bookmarked_count=5, likes_count=3, views_count=100)
    )
    await db_session.commit()

    # 只标脏第一篇
    await redis_client_fixture.set(f"hot:dirty:{ids[0]}", "1", ex=86400)
    await HotService(HotRepository()).recalc_hot_posts(db_session, [ids[0]])

    assert await redis_client_fixture.zscore("hot:posts", post_id_to_member(ids[0])) is not None
    assert await redis_client_fixture.zscore("hot:posts", post_id_to_member(ids[1])) is None
    assert await redis_client_fixture.exists(f"hot:dirty:{ids[0]}") == 0


@pytest.mark.asyncio(loop_scope="session")
async def test_worker_consumes_dirty(client: AsyncClient, auth_token, db_session, redis_client_fixture):
    headers = {"Authorization": f"Bearer {auth_token}"}
    resp = await client.post("/api/v1/posts/", json={
        "title": "hot-worker", "content": "c", "post_status": "published",
        "post_section": "technology", "tag_names": [],
    }, headers=headers)
    post_id = resp.json()["id"]
    await db_session.execute(update(Post).where(Post.id == post_id).values(likes_count=1))
    await db_session.commit()

    await redis_client_fixture.set(f"hot:dirty:{post_id}", "1", ex=86400)
    await recalc_hot_posts_task(None)

    assert await redis_client_fixture.zscore("hot:posts", post_id_to_member(post_id)) is not None
    assert await redis_client_fixture.exists(f"hot:dirty:{post_id}") == 0


# 分页与同分
@pytest.mark.asyncio(loop_scope="session")
async def test_hot_pagination(client: AsyncClient, auth_token, redis_client_fixture):
    headers = {"Authorization": f"Bearer {auth_token}"}
    post_ids = []
    for i in range(5):
        resp = await client.post("/api/v1/posts/", json={
            "title": f"page-{i}", "content": "c", "post_status": "published",
            "post_section": "technology", "tag_names": [],
        }, headers=headers)
        post_ids.append(resp.json()["id"])

    # 直接写分数，避免依赖真实互动
    repo = HotRepository()
    await repo.upsert_scores({
        post_id_to_member(post_ids[0]): 10.0,
        post_id_to_member(post_ids[1]): 20.0,
        post_id_to_member(post_ids[2]): 30.0,
        post_id_to_member(post_ids[3]): 40.0,
        post_id_to_member(post_ids[4]): 50.0,
    })

    page1 = (await client.get("/api/v1/posts/hot", params={"limit": 2})).json()
    assert [p["id"] for p in page1["posts"]] == [post_ids[4], post_ids[3]]
    assert page1["has_more"] is True

    page2 = (await client.get("/api/v1/posts/hot", params={"limit": 2, "cursor": page1["next_cursor"]})).json()
    assert [p["id"] for p in page2["posts"]] == [post_ids[2], post_ids[1]]

    page3 = (await client.get("/api/v1/posts/hot", params={"limit": 2, "cursor": page2["next_cursor"]})).json()
    assert [p["id"] for p in page3["posts"]] == [post_ids[0]]
    assert page3["has_more"] is False


@pytest.mark.asyncio(loop_scope="session")
async def test_hot_pagination_with_ties(client: AsyncClient, auth_token, redis_client_fixture):
    headers = {"Authorization": f"Bearer {auth_token}"}
    ids = []
    for i in range(3):
        resp = await client.post("/api/v1/posts/", json={
            "title": f"tie-{i}", "content": "c", "post_status": "published",
            "post_section": "technology", "tag_names": [],
        }, headers=headers)
        ids.append(resp.json()["id"])

    await HotRepository().upsert_scores({post_id_to_member(ids[0]): 5.0, post_id_to_member(ids[1]): 5.0})

    page1 = (await client.get("/api/v1/posts/hot", params={"limit": 1})).json()
    page2 = (await client.get("/api/v1/posts/hot", params={"limit": 1, "cursor": page1["next_cursor"]})).json()
    got = [page1["posts"][0]["id"], page2["posts"][0]["id"]]
    assert got == [max(ids[0], ids[1]), min(ids[0], ids[1])]   # 同分按 post_id 倒序

# 脏标记与异常
@pytest.mark.asyncio(loop_scope="session")
async def test_bookmark_marks_hot_dirty(client, auth_token, redis_client_fixture):
    headers = {"Authorization": f"Bearer {auth_token}"}
    resp = await client.post("/api/v1/posts/", json={
        "title": "dirty", "content": "c", "post_status": "published",
        "post_section": "technology", "tag_names": [],
    }, headers=headers)
    post_id = resp.json()["id"]

    r = await client.post(f"/api/v1/interactions/bookmarks/posts/{post_id}", headers=headers)
    assert r.status_code == 200
    assert await redis_client_fixture.exists(f"hot:dirty:{post_id}") == 1
    ttl = await redis_client_fixture.ttl(f"hot:dirty:{post_id}")
    assert 86000 < ttl <= 86400


@pytest.mark.asyncio(loop_scope="session")
async def test_hot_invalid_cursor(client: AsyncClient):
    resp = await client.get("/api/v1/posts/hot", params={"cursor": "abc"})
    assert resp.status_code == 400
    assert resp.json()["message"] == "cursor 参数非法"


# 清理热度榜单与脏标记
@pytest_asyncio.fixture(autouse=True, loop_scope="session")
async def clean_hot_redis(redis_client_fixture):
    """每个热度用例前后清空榜单与脏标记"""
    async def _clean():
        await redis_client_fixture.delete("hot:posts")
        async for key in redis_client_fixture.scan_iter("hot:dirty:*"):
            await redis_client_fixture.delete(key)
    await _clean()
    yield
    await _clean()