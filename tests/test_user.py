import pytest
from httpx import AsyncClient

@pytest.mark.asyncio(loop_scope="session")
async def test_register(register_user):
    """ 测试用户注册 """


    resp, payload = await register_user()
    user = resp.json()
    assert user["user_name"] == payload["user_name"]
    assert user["email"] == payload["email"]

@pytest.mark.asyncio(loop_scope="session")
async def test_login_user(client: AsyncClient, register_user):
    """ 测试用户登录 """

    _, payload = await register_user()
    resp = await client.post(
        "/api/v1/auth/login", 
        data={"username": payload["email"], "password": payload["password"]}
    )
    assert resp.status_code == 200
    assert resp.json()["access_token"] and resp.json()["refresh_token"]

@pytest.mark.asyncio(loop_scope="session")
async def test_get_current_user(client: AsyncClient, register_user):
    """ 测试获取用户信息 """
    _, payload = await register_user()
    login = await client.post(
        "/api/v1/auth/login",
        data={"username": payload["email"], "password": payload["password"]}
    )
    token = login.json()["access_token"]
    resp = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    data, _ = resp.json()
    assert data["user_name"] == payload["user_name"]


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
async def test_user_logout(client: AsyncClient, register_user):
    """ 测试用户登出 """
    _, payload = await register_user()
    login = await client.post(
        "/api/v1/auth/login",
        data={"username": payload["email"], "password": payload["password"]}
    )
    access, refresh = login.json()["access_token"], login.json()["refresh_token"]
    headers = {"Authorization": f"Bearer {access}"}

    resp = await client.post("/api/v1/auth/logout", json={"access_token": access, "refresh_token": refresh})
    assert resp.status_code == 200
    assert resp.json()["message"] == "用户成功退出。"      

    after = await client.get("/api/v1/auth/me", headers=headers)
    assert after.status_code == 401
