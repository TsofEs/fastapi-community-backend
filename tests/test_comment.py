import pytest
from httpx import AsyncClient
from unittest.mock import patch

# 创建评论
@pytest.mark.asyncio(loop_scope="session")
async def test_create_comment(client: AsyncClient, create_auth_token):
    """测试创建评论"""
    #1. 创建文章
    author_token = await create_auth_token()
    post_res = await client.post("/api/v1/posts/", json={"title": "测试文章", "content": "测试文章内容", "post_status": "published"}, headers={"Authorization": f"Bearer {author_token}"})
    assert post_res.status_code == 201
    post_id = post_res.json()["id"]
    post_comments_count_pre = post_res.json()["comments_count"]
    #2. 创建评论
    commentor_token = await create_auth_token()
    test_comment_in = {"post_id": post_id, "content": "测试根评论"}
    comment_res = await client.post(f"/api/v1/posts/single/{post_id}/comments/", json=test_comment_in, headers={"Authorization": f"Bearer {commentor_token}"})
    assert comment_res.status_code == 201
    test_comment_in_child = {"post_id": post_id, "content": "测试子评论", "parent_id": comment_res.json()["id"]}
    comment_res_child = await client.post(f"/api/v1/posts/single/{post_id}/comments/", json=test_comment_in_child, headers={"Authorization": f"Bearer {commentor_token}"})
    assert comment_res_child.status_code == 201
    # 验证文章评论数
    post_res = await client.get(f"/api/v1/posts/single/{post_id}")
    assert post_res.json()["comments_count"] == post_comments_count_pre + 2
    # 未登录评论
    comment_res_unauth = await client.post(f"/api/v1/posts/single/{post_id}/comments/", json=test_comment_in)
    assert comment_res_unauth.status_code == 401
    # 评论不存在的文章
    unexist_post_id = 9999
    unexist_post_comment_in = {"post_id": unexist_post_id, "content": "测试评论不存在文章"}
    comment_res_unexist_post = await client.post(f"/api/v1/posts/single/{unexist_post_id}/comments/", json=unexist_post_comment_in, headers={"Authorization": f"Bearer {commentor_token}"})
    assert comment_res_unexist_post.status_code == 400
    # 评论不存在的父级评论
    unexist_parent_id = 9999
    unexist_parent_comment_in = {"post_id": post_id, "content": "测试评论不存在父级评论", "parent_id": unexist_parent_id}
    comment_res_unexist_parent = await client.post(f"/api/v1/posts/single/{post_id}/comments/", json=unexist_parent_comment_in, headers={"Authorization": f"Bearer {commentor_token}"})
    assert comment_res_unexist_parent.status_code == 400
    # 评论内容长度不够
    short_comment_in = {"post_id": post_id, "content": "短评论"}
    comment_res_short = await client.post(f"/api/v1/posts/single/{post_id}/comments/", json=short_comment_in, headers={"Authorization": f"Bearer {commentor_token}"})
    assert comment_res_short.status_code == 422

@pytest.mark.asyncio(loop_scope="session")
async def test_create_comment_exception(client: AsyncClient, db_session, auth_token):
    """测试创建评论异常"""
    with patch("app.repositories.comment_repo.CommentRepository.increase_post_comments_count", side_effect=Exception("数据库评论异常")):
        # 创建文章
        post_res = await client.post("/api/v1/posts/", json={"title": "测试文章", "content": "测试评论异常文章内容", "post_status": "published"}, headers={"Authorization": f"Bearer {auth_token}"})
        assert post_res.status_code == 201
        post_id = post_res.json()["id"]
        exception_comment_in={"post_id": post_id, "content": "测试评论异常内容"}
        with pytest.raises(Exception):
            async with db_session.begin_nested() as nested:
                await client.post(f"/api/v1/posts/single/{post_id}/comments/", json=exception_comment_in, headers={"Authorization": f"Bearer {auth_token}"})
        response = await client.get(f"/api/v1/posts/single/{post_id}/comments/")
        assert response.status_code == 200
        assert response.json()["total"] == 0

@pytest.mark.asyncio(loop_scope="session")
async def test_get_comments(client: AsyncClient, db_session, auth_token):
    """测试获取评论列表"""
    # 创建文章
    post_res = await client.post("/api/v1/posts/", json={"title": "测试文章", "content": "测试文章内容", "post_status": "published"}, headers={"Authorization": f"Bearer {auth_token}"})
    assert post_res.status_code == 201
    post_id = post_res.json()["id"]
    # 创建评论
    test_comments_in = [
        {"post_id": post_id, "content": "测试根评论1"},
        {"post_id": post_id, "content": "测试根评论2"},
        {"post_id": post_id, "content": "测试根评论3"},
        {"post_id": post_id, "content": "测试根评论4"}
    ]
    parent_comment = await client.post(f"/api/v1/posts/single/{post_id}/comments/", json=test_comments_in[0], headers={"Authorization": f"Bearer {auth_token}"})
    assert parent_comment.status_code == 201
    parent_comment_id = parent_comment.json()["id"]
    await client.post(f"/api/v1/posts/single/{post_id}/comments/", json=test_comments_in[1], headers={"Authorization": f"Bearer {auth_token}"})
    await client.post(f"/api/v1/posts/single/{post_id}/comments/", json=test_comments_in[2], headers={"Authorization": f"Bearer {auth_token}"})
    await client.post(f"/api/v1/posts/single/{post_id}/comments/", json=test_comments_in[3], headers={"Authorization": f"Bearer {auth_token}"})
    # 创建子评论
    child_comments_in = [
        {"post_id": post_id, "content": "测试子评论1", "parent_id": parent_comment_id},
        {"post_id": post_id, "content": "测试子评论2", "parent_id": parent_comment_id},
        {"post_id": post_id, "content": "测试子评论3", "parent_id": parent_comment_id},
        {"post_id": post_id, "content": "测试子评论4", "parent_id": parent_comment_id}
    ]
    for child_comment_in in child_comments_in:
        child_comment = await client.post(f"/api/v1/posts/single/{post_id}/comments/", json=child_comment_in, headers={"Authorization": f"Bearer {auth_token}"})
        assert child_comment.status_code == 201
    # 获取评论列表
    commentlist_res = await client.get(f"/api/v1/posts/single/{post_id}/comments/", params={"post_id": post_id, "page": 1, "limit": 3})
    assert commentlist_res.status_code == 200
    assert commentlist_res.json()["total"] == 4
    assert commentlist_res.json()["comment_tree"][0]["root_comment"]["content"] == test_comments_in[0]["content"]
    assert commentlist_res.json()["comment_tree"][1]["root_comment"]["content"] == test_comments_in[1]["content"]
    assert commentlist_res.json()["comment_tree"][2]["root_comment"]["content"] == test_comments_in[2]["content"]
    assert len(commentlist_res.json()["comment_tree"]) == 3
    assert len(commentlist_res.json()["comment_tree"][0]["replies"]) == 4
    # 获取子评论列表
    sub_comments_res = await client.get(f"/api/v1/posts/single/{post_id}/comments/{parent_comment_id}/replies", params={"post_id": post_id, "parent_id": parent_comment_id, "page": 2, "limit": 3})
    assert sub_comments_res.status_code == 200
    assert sub_comments_res.json()["total"] == 4
    assert len(sub_comments_res.json()["comment_tree"]) == 1
    print(f"该列表第一条为：{sub_comments_res.json()['comment_tree'][0]}")
    assert sub_comments_res.json()["comment_tree"][0]["content"] == child_comments_in[3]["content"]

@pytest.mark.asyncio(loop_scope="session")
async def test_update_comment(client: AsyncClient, db_session, auth_token, create_auth_token):
    """测试更新评论"""
    # 创建文章
    post_res = await client.post("/api/v1/posts/", json={"title": "测试文章", "content": "测试文章内容", "post_status": "published"}, headers={"Authorization": f"Bearer {auth_token}"})
    assert post_res.status_code == 201
    post_id = post_res.json()["id"]
    # 创建评论
    original_comment_in={"post_id": post_id, "content": "测试初始评论1"}
    original_comment_res = await client.post(f"/api/v1/posts/single/{post_id}/comments/", json=original_comment_in, headers={"Authorization": f"Bearer {auth_token}"})
    assert original_comment_res.status_code == 201
    assert original_comment_res.json()["content"] == original_comment_in["content"]
    comment_id = original_comment_res.json()["id"]
    # 更新评论
    update_comment_in={"content": "测试更新评论1"}
    update_comment_res = await client.put(f"/api/v1/posts/single/{post_id}/comments/{comment_id}", json=update_comment_in, headers={"Authorization": f"Bearer {auth_token}"})
    assert update_comment_res.status_code == 200
    assert update_comment_res.json()["content"] == update_comment_in["content"]
    # 非作者尝试更新评论
    non_author_auth_token = await create_auth_token()
    non_author_comment_in = {"content": "测试非作者更新评论1"}
    non_author_comment_res = await client.put(f"/api/v1/posts/single/{post_id}/comments/{comment_id}", json=non_author_comment_in, headers={"Authorization": f"Bearer {non_author_auth_token}"})
    assert non_author_comment_res.status_code == 403
    assert non_author_comment_res.json()["detail"] == "无权修改该评论"
    # 未登录尝试更新评论
    unauthorized_comment_in = {"content": "测试未登录更新评论1"}
    unauthorized_comment_res = await client.put(f"/api/v1/posts/single/{post_id}/comments/{comment_id}", json=unauthorized_comment_in)
    assert unauthorized_comment_res.status_code == 401
    # 更新不存在的评论
    unexist_comment_id = 9999
    update_unexist_comment_res = await client.put(f"/api/v1/posts/single/{post_id}/comments/{unexist_comment_id}", json=update_comment_in, headers={"Authorization": f"Bearer {auth_token}"})
    assert update_unexist_comment_res.status_code == 404
    # 更新内容为空
    update_empty_comment_res = await client.put(f"/api/v1/posts/single/{post_id}/comments/{comment_id}", json={"content": ""}, headers={"Authorization": f"Bearer {auth_token}"})
    assert update_empty_comment_res.status_code == 422

@pytest.mark.asyncio(loop_scope="session")
async def test_delete_comment(client: AsyncClient, db_session, create_auth_token):
    """测试删除评论"""
    auth_token = await create_auth_token()
    # 创建文章
    post_res = await client.post("/api/v1/posts/", json={"title": "测试文章", "content": "测试文章内容", "post_status": "published"}, headers={"Authorization": f"Bearer {auth_token}"})
    assert post_res.status_code == 201
    post_id = post_res.json()["id"]
    # 创建评论
    create_comments_in = {"post_id": post_id, "content": "测试删除评论"}
    create_comment_res = await client.post(f"/api/v1/posts/single/{post_id}/comments/", json=create_comments_in, headers={"Authorization": f"Bearer {auth_token}"})
    assert create_comment_res.status_code == 201
    comment_id = create_comment_res.json()["id"]
    post_info = await client.get(f"/api/v1/posts/single/{post_id}")
    post_comments_count_pre = post_info.json()["comments_count"]
    # 删除评论
    delete_comment_res = await client.delete(f"/api/v1/posts/single/{post_id}/comments/{comment_id}", headers={"Authorization": f"Bearer {auth_token}"})
    assert delete_comment_res.status_code == 200
    assert "用户删除评论" in delete_comment_res.json()["message"]
    post_info_after = await client.get(f"/api/v1/posts/single/{post_id}")
    post_comments_count_after = post_info_after.json()["comments_count"]
    assert post_comments_count_after == post_comments_count_pre - 1
    # 非作者尝试删除评论
    non_author_comment_in = {"post_id": post_id, "content": "测试非正常删除评论"}
    comment_res = await client.post(f"/api/v1/posts/single/{post_id}/comments/", json=non_author_comment_in, headers={"Authorization": f"Bearer {auth_token}"})
    assert comment_res.status_code == 201
    non_author_comment_id = comment_res.json()["id"]
    non_author_auth_token = await create_auth_token()
    non_author_delete_comment_res = await client.delete(f"/api/v1/posts/single/{post_id}/comments/{non_author_comment_id}", headers={"Authorization": f"Bearer {non_author_auth_token}"})
    assert non_author_delete_comment_res.status_code == 403
    # 未登录尝试删除评论
    unauthorized_delete_comment_res = await client.delete(f"/api/v1/posts/single/{post_id}/comments/{comment_id}")
    assert unauthorized_delete_comment_res.status_code == 401
    # 删除不存在的评论
    unexist_comment_id = 9999
    delete_unexist_comment_res = await client.delete(f"/api/v1/posts/single/{post_id}/comments/{unexist_comment_id}", headers={"Authorization": f"Bearer {auth_token}"})
    assert delete_unexist_comment_res.status_code == 404