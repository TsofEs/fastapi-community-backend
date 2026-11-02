import pytest
from httpx import AsyncClient, ASGITransport


from app.schemas.user_schema import UserCreate, UserLogin
@pytest.mark.asyncio(loop_scope="session")
async def test_register(client: AsyncClient):
    """ 测试用户注册 """
    register_data = {
        "user_name": "new_user",
        "email": "new_user@example.com",
        "password": "password1234"
    }
    response = await client.post("/api/v1/auth/register", json=register_data)
    assert response.status_code == 200
    user = response.json()
    assert user['user_name'] == "new_user"
    assert user['email'] == "new_user@example.com"

@pytest.mark.asyncio(loop_scope="session")
async def test_login_user(client: AsyncClient):
    """ 测试用户登录 """
    login_data = {
        "username": "new_user",
        "password": "password1234"
    }
    response = await client.post("/api/v1/auth/login", data=login_data)
    assert response.status_code == 200
    access_token = response.json()["access_token"]
    refresh_token = response.json()["refresh_token"]
    assert access_token is not None
    assert refresh_token is not None

@pytest.mark.asyncio(loop_scope="session")
async def test_get_current_user(client: AsyncClient):
    """ 测试获取用户信息 """
    # 先登录，获取 Token
    login_data = {
        "username": "new_user",
        "password": "password1234"
    }
    login_resp = await client.post("/api/v1/auth/login", data=login_data)
    assert login_resp.status_code == 200    
    access_token = login_resp.json()["access_token"]

    # 用 Token 获取用户信息
    headers = {"Authorization": f"Bearer {access_token}"}
    resp = await client.get("/api/v1/auth/me", headers=headers)

    # 验证返回的用户信息
    data, token = resp.json()
    assert data["user_name"] == "new_user"
    assert data["email"] == "new_user@example.com"
    assert "password" not in data

@pytest.mark.asyncio(loop_scope="session")
async def test_update_current_user(client: AsyncClient, auth_token: str, mock_cos_client):
    """ 测试更新用户信息 """
    # 先登录，获取修改前的用户信息
    headers = {"Authorization": f"Bearer {auth_token}"}
    response = await client.get("/api/v1/auth/me", headers=headers)
    assert response.status_code == 200
    data, token = response.json()

    # 测试图片文件
    test_file_content = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
                         b"\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82")
    files = {"avatar_file": ("avatar.png", test_file_content, "image/png")}
    # 更新用户信息
    update_data = {
        "user_name": "new_user_updated",
        "email": "new_user_updated@example.com",
        "mobile_number": "1234567890"
    }

    update_resp = await client.patch("/api/v1/user/modify", headers=headers, data=update_data, files=files)
    assert update_resp.status_code == 200
    new_data = update_resp.json()
    # 验证返回的用户信息
    assert new_data["user_name"] == update_data["user_name"]
    assert new_data["email"] == update_data["email"]
    assert new_data["mobile_number"] == update_data["mobile_number"]

    # 验证mock函数调用
    mock_cos_client.put_object.assert_called_once()
    call_args = mock_cos_client.put_object.call_args[1]
    assert call_args["Key"].startswith("avatars/")
    assert call_args["Bucket"].startswith("community-")

    # 对比修改前的用户信息和修改后的用户信息
    assert data["user_name"] != new_data["user_name"]
    assert data["email"] != new_data["email"]
    assert data["mobile_number"] != new_data["mobile_number"]

@pytest.mark.asyncio(loop_scope="session")
async def test_user_logout(client: AsyncClient):
    """ 测试用户登出 """
    # 先登录，获取 token 和 refresh_token
    login_data = {
        "username": "new_user",
        "password": "password1234"
    }
    response = await client.post("/api/v1/auth/login", data=login_data)
    assert response.status_code == 200
    access_token = response.json()["access_token"]
    refresh_token = response.json()["refresh_token"]
    headers = {"Authorization": f"Bearer {access_token}"}
    resp_pre = await client.get("/api/v1/auth/me", headers=headers)
    assert resp_pre.status_code == 200
    data, token = resp_pre.json()
    assert data["user_name"] == "new_user"
    # 用 token 与 refresh_token 进行用户登出
    logout_data = {
        "access_token": access_token,
        "refresh_token": refresh_token
    }
    response = await client.post("/api/v1/auth/logout", json=logout_data)
    assert response.status_code == 200
    assert response.json() == {"message": "Logged out successfully"}
    # 登出后检查能否访问用户信息
    resp_post = await client.get("/api/v1/auth/me", headers=headers)
    assert resp_post.status_code == 401