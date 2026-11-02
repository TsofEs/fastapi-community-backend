import pytest
from httpx import AsyncClient
from redis import Redis
from unittest.mock import patch, AsyncMock
from sqlalchemy import select, func
from datetime import datetime

from app.schemas.post_schema import PostCreate
from app.models.post import Post
from app.models.tag import Tag
from app.models.association import post_tag
from app.main import app
from app.api.dependencies import get_arq_pool

@pytest.mark.asyncio(loop_scope="session")
async def test_create_or_get_tags(db_session, post_service):
    """测试创建或获取标签"""
    test_tag_names1 = ["tag1", "tag2"]
    test_tag_names2 = ["tag2", "tag3"]
    tags1 = await post_service.create_or_get_tags(db_session, test_tag_names1)
    tags2 = await post_service.create_or_get_tags(db_session, test_tag_names2)
    tag_names1 = [tag.name for tag in tags1]
    tag_names2 = [tag.name for tag in tags2]
    assert set(tag_names1) == set(test_tag_names1)
    assert set(tag_names2) == set(test_tag_names2)

@pytest.mark.asyncio(loop_scope="session")
async def test_create_post(client: AsyncClient, db_session, auth_token, expired_auth_token):
    user_response = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {auth_token}"})
    assert user_response.status_code == 200
    current_user = user_response.json()[0]
    assert current_user['posts_count'] == 0
    """测试创建文章"""
    test_post_in = {
        "title": "test_post",
        "content": "test_content",
        "post_status": "published",
        "post_section": "technology",
        "tag_names": ["tag4", "tag6"],
    }
    response = await client.post("/api/v1/posts/", json=test_post_in, headers={"Authorization": f"Bearer {auth_token}"})
    assert response.status_code == 201
    post = response.json()

    user_response = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {auth_token}"})
    current_user = user_response.json()[0]

    tag_result = await db_session.execute(select(post_tag.c.tag_id).where(post_tag.c.post_id == post['id']))
    tag_ids = tag_result.scalars()
    tag_name_result = await db_session.execute(select(Tag.name).where(Tag.id.in_(tag_ids)))
    tag_names = tag_name_result.scalars()

    assert post['title'] == test_post_in['title']
    assert post['content'] == test_post_in['content']
    assert post['post_status'] == test_post_in['post_status']
    assert post['post_section'] == test_post_in['post_section']
    assert set(post['tags']) == set(test_post_in['tag_names'])
    assert post['author_id'] == current_user['id']
    assert current_user['posts_count'] == 1
    assert set(test_post_in['tag_names']) <= set(tag_names)


    """测试未登录用户创建文章"""
    test_unauth_post_in = {
        "title": "test_unauth_post",
        "content": "test_unauth_content",
        "post_status": "published",
        "post_section": "technology",
        "tag_names": ["tag4", "tag6"],
    }
    response = await client.post("/api/v1/posts/", json=test_unauth_post_in)
    assert response.status_code == 401

    """测试无效token用户创建文章"""
    response = await client.post("/api/v1/posts/", json=test_post_in, headers={"Authorization": "Bearer invalid_token"})
    assert response.status_code == 401
    """测试过期token用户创建文章"""
    response = await client.post("/api/v1/posts/", json=test_post_in, headers={"Authorization": f"Bearer {expired_auth_token}"})
    assert response.status_code == 401
    assert "expired" in response.json()["detail"]["code"].lower()
    """测试输入标题为空的文章"""
    test_title_null_post_in = {
        "title": "",
        "content": "test_content",
        "post_status": "published",
        "post_section": "technology",
        "tag_names": ["tag4", "tag6"],
    }
    response = await client.post("/api/v1/posts/", json=test_title_null_post_in, headers={"Authorization": f"Bearer {auth_token}"})
    assert response.status_code == 422
    assert "title" in response.json()["detail"][0]["loc"]
    """测试输入标题过长的文章"""
    test_title_long_post_in = {
        "title": "a" * 256,
        "content": "test_content",
        "post_status": "published",
        "post_section": "technology",
        "tag_names": ["tag4", "tag6"],
    }
    response = await client.post("/api/v1/posts/", json=test_title_long_post_in, headers={"Authorization": f"Bearer {auth_token}"})
    assert response.status_code == 422
    assert "title" in response.json()["detail"][0]["loc"]
    """测试输入内容为空的文章"""
    test_content_null_post_in = {
        "title": "test_content",
        "content": "",
        "post_status": "published",
        "post_section": "technology",
        "tag_names": ["tag4", "tag6"],
    }
    response = await client.post("/api/v1/posts/", json=test_content_null_post_in, headers={"Authorization": f"Bearer {auth_token}"})
    assert response.status_code == 422
    assert "content" in response.json()["detail"][0]["loc"]
    """测试section输入错误的文章"""
    test_section_invalid_post_in = {
        "title": "test_section_invalid_post",
        "content": "test_section_invalid_content",
        "post_status": "published",
        "post_section": "invalid_section",
        "tag_names": ["tag4", "tag6"],
    }
    response = await client.post("/api/v1/posts/", json=test_section_invalid_post_in, headers={"Authorization": f"Bearer {auth_token}"})
    assert response.status_code == 422
    assert "post_section" in response.json()["detail"][0]["loc"]

@pytest.mark.asyncio(loop_scope="session")
async def test_create_post_exception(client: AsyncClient, db_session, auth_token, post_service, user_service):
    """测试repo层抛出异常时数据库回滚"""
    with patch("app.repositories.post_repo.PostRepository.increase_posts_count", side_effect=Exception("数据库异常")):
        test_exception_post_in = PostCreate(
            title = "repo_exception_test_post",
            content = "repo_exception_test_content",
            post_status = "published",
            post_section = "technology",
            tag_names = ["tag4", "tag6"],
        )
        user_response = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {auth_token}"})
        current_user_id = user_response.json()[0]["id"]
        current_user = await user_service.get_user(db_session, current_user_id, "id")
        with pytest.raises(Exception):
            async with db_session.begin_nested() as nested:
                await post_service.create_post(db_session, current_user, test_exception_post_in)
    
    result = await db_session.execute(select(Post).where(Post.title == test_exception_post_in.title))
    assert result.scalar_one_or_none() is None

@pytest.mark.asyncio(loop_scope="session")
async def test_get_posts(client: AsyncClient, db_session, auth_token):
    """测试获取文章列表"""
    #1. 正常文章列表
    test_posts_in = [
        {
            "title": "test_post1",
            "content": "test_content1,keyword is ThisKey,this",
            "post_status": "published",
            "post_section": "technology",
            "tag_names": ["tag1", "tag2"],
        },
        {
            "title": "test_post2",
            "content": "test_content2,THIS",
            "post_status": "published",
        },
        {
            "title": "test_post3",
            "content": "test_content3",
            "post_status": "published",
            "post_section": "technology",
            "tag_names": ["tag3", "tag4"],
        },
    ]
    await client.post("/api/v1/posts/", json=test_posts_in[0], headers={"Authorization": f"Bearer {auth_token}"})
    await client.post("/api/v1/posts/", json=test_posts_in[1], headers={"Authorization": f"Bearer {auth_token}"})
    await client.post("/api/v1/posts/", json=test_posts_in[2], headers={"Authorization": f"Bearer {auth_token}"})
    response = await client.get("/api/v1/posts/", params={"sorted_by": "created_at", "page": 2, "limit": 3})
    assert response.status_code == 200
    assert "total" in response.json()
    #assert response.json()["total"] == 4
    #assert len(response.json()["posts"]) == 1

    #2. 非发布状态文章查询
    test_draft_post_in = {
        "title": "draft_post",
        "content": "draft_content",
        "post_status": "draft",
        "post_section": "technology",
        "tag_names": ["tag4", "tag6"],
    }
    await client.post("/api/v1/posts/", json=test_draft_post_in, headers={"Authorization": f"Bearer {auth_token}"})
    draft_response = await client.get("/api/v1/posts/", params={"search_type": "title", "keyword": "draft_post"})
    assert draft_response.status_code == 200
    assert draft_response.json()["total"] == 0

    #3. 按section过滤查询
    tech_response = await client.get("/api/v1/posts/", params={"section": "technology", "sorted_by": "created_at"})
    assert tech_response.status_code == 200
    assert tech_response.json()["total"] == 3

    general_response = await client.get("/api/v1/posts/", params={"section": "general", "sorted_by": "created_at"})
    assert general_response.status_code == 200
    #assert general_response.json()["total"] == 1

    #4. 关键字过滤查询
    keyword_response = await client.get("/api/v1/posts/", params={"keyword": "this", "sorted_by": "revelance"})
    assert keyword_response.status_code == 200
    assert keyword_response.json()["total"] == 2
    assert keyword_response.json()["posts"][0]["title"] == "test_post1"

@pytest.mark.asyncio(loop_scope="session")
async def test_get_post(client: AsyncClient, db_session, auth_token):
    """测试获取文章详情"""
    #1. 正常获取文章详情
    test_post_in = {
        "title": "test_post_detail",
        "content": "test_content",
        "post_status": "published",
        "post_section": "technology",
        "tag_names": ["tag1", "tag2"],
    }
    create_response = await client.post("/api/v1/posts/", json=test_post_in, headers={"Authorization": f"Bearer {auth_token}"})
    assert create_response.status_code == 201
    post_id = create_response.json()["id"]
    response = await client.get(f"/api/v1/posts/single/{post_id}")
    assert response.status_code == 200
    assert response.json()["title"] == test_post_in["title"]
    assert response.json()["content"] == test_post_in["content"]

    #2. 获取不存在的文章详情
    inexistent_post_id = 9999
    inexistent_response = await client.get(f"/api/v1/posts/single/{inexistent_post_id}")
    assert inexistent_response.status_code == 404

    #3. 验证作者名
    user_response = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {auth_token}"})
    author = user_response.json()[0]["user_name"]
    assert response.json()["author"] == author

    #4. 删除后验证
    await client.delete(f"/api/v1/posts/author/{post_id}", headers={"Authorization": f"Bearer {auth_token}"})
    delete_response = await client.get(f"/api/v1/posts/single/{post_id}")
    assert delete_response.status_code == 404

@pytest.mark.asyncio(loop_scope="session")
async def test_update_post(client: AsyncClient, db_session, create_auth_token):
    """测试修改文章"""
    valid_token = await create_auth_token()
    #1. 正常修改文章
    create_post_in = {
        "title": "create_post_test",
        "content": "create_post_test_content",
        "post_status": "published",
        "post_section": "technology",
        "tag_names": ["tag1", "tag2"],
    }
    test_update_post_in = {
        "title": "update_post_test",
        "content": "update_post_test_content",
        "post_status": "published",
        "post_section": "technology",
        "tag_names": ["tag4", "tag6"],
    }
    response = await client.post("/api/v1/posts/", json=create_post_in, headers={"Authorization": f"Bearer {valid_token}"})
    assert response.status_code == 201
    post_id = response.json()["id"]
    assert response.json()["title"] == create_post_in["title"]
    assert response.json()["content"] == create_post_in["content"]
    assert set(response.json()["tags"]) == set(create_post_in["tag_names"])
    update_response = await client.put(f"/api/v1/posts/single/{post_id}", json=test_update_post_in, headers={"Authorization": f"Bearer {valid_token}"})
    assert update_response.status_code == 200
    assert update_response.json()["title"] == test_update_post_in["title"]
    assert update_response.json()["content"] == test_update_post_in["content"]
    assert set(update_response.json()["tags"]) == set(test_update_post_in["tag_names"])

    #2. 非作者修改文章
    non_author_auth_token = await create_auth_token()
    test_non_author_update_post_in = {
        "title": "non_author_update_post_test",
        "content": "non_author_update_post_test_content",
        "post_status": "published",
        "post_section": "technology",
        "tag_names": ["tag3", "tag7"],
    }
    non_author_update_response = await client.put(f"/api/v1/posts/single/{post_id}", json=test_non_author_update_post_in, headers={"Authorization": f"Bearer {non_author_auth_token}"})
    assert non_author_update_response.status_code == 403

    #3. 未登录修改文章
    unauthorized_update_response = await client.put(f"/api/v1/posts/single/{post_id}", json=test_update_post_in)
    assert unauthorized_update_response.status_code == 401

    #4. 更新不存在的文章
    inexistent_post_id = 9999
    inexistent_update_response = await client.put(f"/api/v1/posts/single/{inexistent_post_id}", json=test_update_post_in, headers={"Authorization": f"Bearer {valid_token}"})
    assert inexistent_update_response.status_code == 404

    #5. 已发布文章更新为草稿
    test_published_post_in = {
        "title": "published_post_test",
        "content": "published_post_test_content",
        "post_status": "draft",
        "post_section": "technology",
        "tag_names": ["tag4", "tag6"],
    }
    update_response = await client.put(f"/api/v1/posts/single/{post_id}", json=test_published_post_in, headers={"Authorization": f"Bearer {valid_token}"})
    assert update_response.status_code == 400

    #6. 更新标题为空
    test_blank_title_post_in = {
        "title": "",
        "content": "blank_title_post_test_content",
        "post_status": "published",
        "post_section": "technology",
        "tag_names": ["tag4", "tag6"],
    }
    blank_title_update_response = await client.put(f"/api/v1/posts/single/{post_id}", json=test_blank_title_post_in, headers={"Authorization": f"Bearer {valid_token}"})
    assert blank_title_update_response.status_code == 422

@pytest.mark.asyncio(loop_scope="session")
async def test_delete_post(client: AsyncClient, db_session, create_auth_token):
    """测试删除文章"""
    auth_token = await create_auth_token()
    #1. 作者正常删除文章
    create_post_in = {
        "title": "create_delete_test_post",
        "content": "create_delete_test_content",
        "post_status": "published",
        "post_section": "technology",
        "tag_names": ["tag1", "tag2"],
    }
    create_response = await client.post("/api/v1/posts/", json=create_post_in, headers={"Authorization": f"Bearer {auth_token}"})
    assert create_response.status_code == 201
    post_id = create_response.json()["id"]

    author_response = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {auth_token}"})
    author_posts_count_pre = author_response.json()[0]["posts_count"]  # 查询作者文章数

    # 非作者删除文章
    non_author_auth_token = await create_auth_token()
    non_author_delete_response = await client.delete(f"/api/v1/posts/author/{post_id}", headers={"Authorization": f"Bearer {non_author_auth_token}"})
    assert non_author_delete_response.status_code == 403
    # 未登录删除文章
    unauthorized_delete_response = await client.delete(f"/api/v1/posts/author/{post_id}")
    assert unauthorized_delete_response.status_code == 401

    author_delete_response = await client.delete(f"/api/v1/posts/author/{post_id}", headers={"Authorization": f"Bearer {auth_token}"})  # 执行文章删除
    assert author_delete_response.status_code == 200
    assert "作者删除文章" in author_delete_response.json()["message"]
    # 删除后验证文章列表不显示
    list_response = await client.get("/api/v1/posts/")
    assert post_id not in [post["id"] for post in list_response.json()["posts"]]
    # 删除后验证作者文章数减1
    author_response = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {auth_token}"})
    author_posts_count_after = author_response.json()[0]["posts_count"]
    assert author_posts_count_after == author_posts_count_pre - 1
    #2. 删除不存在文章
    dup_delete_response = await client.delete(f"/api/v1/posts/author/{post_id}", headers={"Authorization": f"Bearer {auth_token}"})
    assert dup_delete_response.status_code == 404
    post_id = 9999
    non_exist_delete_response = await client.delete(f"/api/v1/posts/author/{post_id}", headers={"Authorization": f"Bearer {auth_token}"})
    assert non_exist_delete_response.status_code == 404

@pytest.mark.asyncio(loop_scope="session")
async def test_feed_push(client: AsyncClient, db_session, auth_token):
    """测试feed流异步推送"""
    #print("NO4函数")
    mock_enqueue = AsyncMock()
    async def override_get_arq_pool():
        return AsyncMock(enqueue_job=mock_enqueue)
    app.dependency_overrides[get_arq_pool] = override_get_arq_pool

    test_feed_push_post_in = {
        "title": "feed_push_test_post",
        "content": "feed_push_test_content",
        "post_status": "published",
        "post_section": "technology",
        "tag_names": ["tag4", "tag6"],
    }
    response = await client.post("/api/v1/posts/", json=test_feed_push_post_in, headers={"Authorization": f"Bearer {auth_token}"})
    assert response.status_code == 201
    # 验证mock_enqueue_job被调用，且参数为push_feed_task
    post = response.json()
    mock_enqueue.assert_called_once_with("push_feed_task", post["id"], post["author_id"], datetime.fromisoformat(post["created_at"]))