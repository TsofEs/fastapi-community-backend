import pytest
from httpx import AsyncClient

@pytest.mark.asyncio(loop_scope="session")
async def test_post_like(client: AsyncClient, create_auth_token, redis_client_fixture):
    """测试文章点赞"""
    author_token = await create_auth_token()
    user_token = await create_auth_token()
    user_res = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {user_token}"}
    )

    user_id = user_res.json()[0]["id"]
    #1. 创建文章
    post_create_response = await client.post(
        "/api/v1/posts/",
        json={
            "title": "test post",
            "post_status": "published",
            "content": "test content",
            "tag_names": ["test_tag1", "test_tag2"],
        },
        headers={"Authorization": f"Bearer {author_token}"}
    )
    assert post_create_response.status_code == 201
    post_id = post_create_response.json()["id"]
    author_id = post_create_response.json()["author_id"]

    #2. 文章点赞
    test_post_like = await client.post(
        f"/api/v1/interactions/likes/posts/{post_id}",
        params={"author_id": author_id},
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert test_post_like.status_code == 200
    assert test_post_like.json()["post_is_liked"] == True
    post_res = await client.get(
        f"/api/v1/posts/single/{post_id}",
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert post_res.status_code == 200
    assert post_res.json()["likes_count"] == 1
    assert post_res.json()["is_liked"] == True

    #验证redis SET集在点赞集合中
    POST_LIKE_USER_KEY_PREFIX = "post_liked_user:"
    POST_KEY_PREFIX = "post:"
    post_liked_user_key = f"{POST_LIKE_USER_KEY_PREFIX}:{post_id}"
    post_key = f"{POST_KEY_PREFIX}:{post_id}"
    is_member = await redis_client_fixture.sismember(post_liked_user_key, user_id)
    assert is_member
    likes_count = await redis_client_fixture.hget(post_key, "likes_count")
    assert int(likes_count) == 1

    #3. 取消文章点赞
    test_cancel_post_like = await client.delete(
        f"/api/v1/interactions/likes/posts/{post_id}",
        params={"author_id": author_id},
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert test_cancel_post_like.status_code == 200
    assert test_cancel_post_like.json()["post_is_liked"] == False
    post_res = await client.get(
        f"/api/v1/posts/single/{post_id}",
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert post_res.status_code == 200
    assert post_res.json()["likes_count"] == 0
    #验证redis SET集在点赞集合中
    is_member_after = await redis_client_fixture.sismember(post_liked_user_key, user_id)
    assert not is_member_after
    likes_count_after = await redis_client_fixture.hget(post_key, "likes_count")
    assert int(likes_count_after) == 0

    #4. 未登录用户点赞文章
    test_unauthorized_post_like = await client.post(
        f"/api/v1/interactions/likes/posts/{post_id}",
        params={"author_id": author_id},
    )
    assert test_unauthorized_post_like.status_code == 401
    test_unauthorized_cancel_post_like = await client.delete(
        f"/api/v1/interactions/likes/posts/{post_id}",
        params={"author_id": author_id},
    )
    assert test_unauthorized_cancel_post_like.status_code == 401

    #5. 点赞不存在的文章
    unexist_post_id = 999999
    test_post_like = await client.post(
        f"/api/v1/interactions/likes/posts/{unexist_post_id}",
        params={"author_id": author_id},
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert test_post_like.status_code == 404

@pytest.mark.asyncio(loop_scope="session")
async def test_comment_like(client: AsyncClient, create_auth_token):
    """测试评论点赞"""
    #1. 创建用户
    author_token = await create_auth_token()
    commentor_token = await create_auth_token()
    user_token = await create_auth_token()
    #2. 创建文章
    post_create_response = await client.post(
        "/api/v1/posts/",
        json={
            "title": "test post",
            "post_status": "published",
            "content": "test content",
            "tag_names": ["test_tag1", "test_tag2"],
        },
        headers={"Authorization": f"Bearer {author_token}"}
    )
    assert post_create_response.status_code == 201
    post_id = post_create_response.json()["id"]
    #3. 创建评论
    comment_create_response = await client.post(
        f"/api/v1/posts/single/{post_id}/comments/",
        json={
            "post_id": post_id,
            "content": "test comment",
        },
        headers={"Authorization": f"Bearer {commentor_token}"}
    )
    assert comment_create_response.status_code == 201
    comment_id = comment_create_response.json()["id"]
    commenter_id = comment_create_response.json()["user_id"]
    #4. 评论点赞
    test_comment_like = await client.post(
        f"/api/v1/interactions/likes/comments/{comment_id}",
        params={"commenter_id": commenter_id},
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert test_comment_like.status_code == 200
    assert test_comment_like.json()["comment_is_liked"] == True
    #查询评论状态
    comment_res = await client.get(
        f"/api/v1/posts/single/{post_id}/comments/", 
        headers={"Authorization": f"Bearer {user_token}"})
    assert comment_res.status_code == 200
    assert comment_res.json()["comment_tree"][0]["root_comment"]["is_liked"] == True
    assert comment_res.json()["comment_tree"][0]["root_comment"]["likes_count"] == 1
    #5. 取消评论点赞
    test_cancel_comment_like = await client.delete(
        f"/api/v1/interactions/likes/comments/{comment_id}",
        params={"commenter_id": commenter_id},
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert test_cancel_comment_like.status_code == 200
    assert test_cancel_comment_like.json()["comment_is_liked"] == False
    #查询评论状态
    comment_res = await client.get(
        f"/api/v1/posts/single/{post_id}/comments/", 
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert comment_res.status_code == 200
    assert comment_res.json()["comment_tree"][0]["root_comment"]["is_liked"] == False
    assert comment_res.json()["comment_tree"][0]["root_comment"]["likes_count"] == 0
    #6. 子评论点赞
    parent_comment_id = comment_create_response.json()["id"]
    sub_comment_create_response = await client.post(
        f"/api/v1/posts/single/{post_id}/comments/",
        json={
            "post_id": post_id,
            "parent_id": parent_comment_id,
            "content": "test sub comment",
        },
        headers={"Authorization": f"Bearer {commentor_token}"}
    )
    assert sub_comment_create_response.status_code == 201
    sub_comment_id = sub_comment_create_response.json()["id"]
    test_sub_comment_like = await client.post(
        f"/api/v1/interactions/likes/comments/{sub_comment_id}",
        params={"commenter_id": commenter_id},
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert test_sub_comment_like.status_code == 200
    assert test_sub_comment_like.json()["comment_is_liked"] == True
    sub_comment_res = await client.get(
        f"/api/v1/posts/single/{post_id}/comments/{parent_comment_id}/replies", 
        headers={"Authorization": f"Bearer {user_token}"})
    assert sub_comment_res.status_code == 200
    assert sub_comment_res.json()["comment_tree"][0]["is_liked"] == True
    assert sub_comment_res.json()["comment_tree"][0]["likes_count"] == 1

    test_cancel_sub_comment_like = await client.delete(
        f"/api/v1/interactions/likes/comments/{sub_comment_id}",
        params={"commenter_id": commenter_id},
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert test_cancel_sub_comment_like.status_code == 200
    assert test_cancel_sub_comment_like.json()["comment_is_liked"] == False
    sub_comment_res = await client.get(
        f"/api/v1/posts/single/{post_id}/comments/{parent_comment_id}/replies", 
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert sub_comment_res.status_code == 200
    assert sub_comment_res.json()["comment_tree"][0]["is_liked"] == False
    assert sub_comment_res.json()["comment_tree"][0]["likes_count"] == 0

    #7. 未登录用户点赞评论
    test_unauthorized_comment_like = await client.post(
        f"/api/v1/interactions/likes/comments/{comment_id}",
        params={"commenter_id": commenter_id}
    )
    assert test_unauthorized_comment_like.status_code == 401

@pytest.mark.asyncio(loop_scope="session")
async def test_follow_user(client: AsyncClient, create_auth_token):
    """测试关注用户"""
    #1. 创建用户
    follower_token = await create_auth_token()
    following_token = await create_auth_token()
    following_res = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {following_token}"})
    assert following_res.status_code == 200
    following_id = following_res.json()[0]["id"]
    follower_res = await client.get(
        "/api/v1/auth/me", 
        headers={"Authorization": f"Bearer {follower_token}"}
    )
    assert follower_res.status_code == 200
    follower_id = follower_res.json()[0]["id"]
    #2. 关注用户
    test_follow_user = await client.post(
        f"/api/v1/interactions/follow/{following_id}",
        headers={"Authorization": f"Bearer {follower_token}"}
    )
    assert test_follow_user.status_code == 200
    assert test_follow_user.json()["user_is_followed"] == True
    following_res = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {following_token}"})
    assert following_res.status_code == 200
    assert following_res.json()[0]["followers_count"] == 1
    follower_res = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {follower_token}"})
    assert follower_res.status_code == 200
    assert follower_res.json()[0]["followings_count"] == 1
    #3. 取消关注用户
    test_cancel_follow_user = await client.delete(
        f"/api/v1/interactions/follow/{following_id}",
        headers={"Authorization": f"Bearer {follower_token}"}
    )
    assert test_cancel_follow_user.status_code == 200
    assert test_cancel_follow_user.json()["user_is_followed"] == False
    cancel_following_res = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {following_token}"})
    assert cancel_following_res.status_code == 200
    assert cancel_following_res.json()[0]["followers_count"] == 0
    cancel_follower_res = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {follower_token}"})
    assert cancel_follower_res.status_code == 200
    assert cancel_follower_res.json()[0]["followings_count"] == 0
    #4. 未登录用户关注用户
    test_unauthorized_follow_user = await client.post(
        f"/api/v1/interactions/follow/{following_id}"
    )
    assert test_unauthorized_follow_user.status_code == 401
    #5. 关注不存在的用户
    unexist_folling_id = 999999
    test_unexist_follow_user = await client.post(
        f"/api/v1/interactions/follow/{unexist_folling_id}",
        headers={"Authorization": f"Bearer {follower_token}"}
    )
    assert test_unexist_follow_user.status_code == 404
    #6. 关注自自己
    test_follow_self = await client.post(
        f"/api/v1/interactions/follow/{follower_id}",
        headers={"Authorization": f"Bearer {follower_token}"}
    )
    assert test_follow_self.status_code == 400

@pytest.mark.asyncio(loop_scope="session")
async def test_bookmark_post(client: AsyncClient, create_auth_token):
    """测试文章收藏"""
    #1. 创建用户
    author_token = await create_auth_token()
    user_token = await create_auth_token()
    #2. 创建文章
    post_create_response = await client.post(
        "/api/v1/posts/",
        json={
            "title": "test post",
            "post_status": "published",
            "content": "test content",
            "tag_names": ["test_tag1", "test_tag2"],
        },
        headers={"Authorization": f"Bearer {author_token}"}
    )
    assert post_create_response.status_code == 201
    post_id = post_create_response.json()["id"]
    #3. 收藏文章
    test_bookmark = await client.post(
        f"/api/v1/interactions/bookmarks/posts/{post_id}",
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert test_bookmark.status_code == 200
    assert test_bookmark.json()["post_is_bookmarked"] == True

    post_bookmark_res = await client.get(f"/api/v1/posts/single/{post_id}", headers={"Authorization": f"Bearer {user_token}"})
    assert post_bookmark_res.status_code == 200
    assert post_bookmark_res.json()["is_bookmarked"] == True
    #assert post_bookmark_res.json()["bookmarked_count"] == 1    /收藏文章不删除文章详情缓存，所以该项无法测试

    user_res = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {user_token}"})
    assert user_res.status_code == 200
    assert user_res.json()[0]["bookmarks_count"] == 1

    #4. 取消收藏文章
    test_cancel_bookmark = await client.delete(
        f"/api/v1/interactions/bookmarks/posts/{post_id}",
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert test_cancel_bookmark.status_code == 200
    assert test_cancel_bookmark.json()["post_is_bookmarked"] == False

    post_cancel_bookmark_res = await client.get(f"/api/v1/posts/single/{post_id}", headers={"Authorization": f"Bearer {user_token}"})
    assert post_cancel_bookmark_res.status_code == 200
    assert post_cancel_bookmark_res.json()["is_bookmarked"] == False

    user_cancel_bookmark_res = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {user_token}"})
    assert user_cancel_bookmark_res.status_code == 200
    assert user_cancel_bookmark_res.json()[0]["bookmarks_count"] == 0

    #5. 未登录用户收藏文章
    test_unauthorized_bookmark = await client.post(
        f"/api/v1/interactions/bookmarks/posts/{post_id}"
    )
    assert test_unauthorized_bookmark.status_code == 401

    #6. 收藏不存在的文章
    unexist_post_id = 999999
    test_unexist_bookmark = await client.post(
        f"/api/v1/interactions/bookmarks/posts/{unexist_post_id}",
        headers={"Authorization": f"Bearer {user_token}"}
    )
    assert test_unexist_bookmark.status_code == 404