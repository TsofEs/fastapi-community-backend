import uuid
import pytest
from httpx import AsyncClient
from app.core.redis_client import redis_client


@pytest.mark.asyncio(loop_scope="session")
async def test_send_code_success(client: AsyncClient, mock_arq_pool):
    email = f"send_{uuid.uuid4().hex[:8]}@example.com"
    resp = await client.post("/api/v1/auth/send-code", params={"email": email})
    assert resp.status_code == 200
    assert resp.json()["message"] == "验证码已发送"

    code = await redis_client.get(f"email_verification_code:{email}")
    assert code is not None
    assert len(code) == 6 and code.isdigit()

    ttl = await redis_client.ttl(f"email_verification_code:{email}")
    assert 0 < ttl <= 300

    # 验证码通过 ARQ 入队发送邮件
    mock_arq_pool.enqueue_job.assert_awaited()
    job = mock_arq_pool.enqueue_job.await_args
    assert job.args[0] == "send_verification_email_task"
    assert job.args[1] == email


@pytest.mark.asyncio(loop_scope="session")
async def test_register_success(client: AsyncClient, register_user):
    resp, payload = await register_user()
    data = resp.json()
    assert data["user_name"] == payload["user_name"]
    assert data["email"] == payload["email"]
    assert "password" not in data and "hashed_password" not in data

    login = await client.post(
        "/api/v1/auth/login",
        data={"username": payload["email"], "password": payload["password"]},
    )
    assert login.status_code == 200
    assert login.json()["access_token"]


@pytest.mark.asyncio(loop_scope="session")
async def test_register_wrong_code(client: AsyncClient, register_user):
    resp, _ = await register_user(code="000000", expect_status=400)
    assert resp.json()["message"] == "验证码错误"


@pytest.mark.asyncio(loop_scope="session")
async def test_register_missing_code(client: AsyncClient, mock_arq_pool):
    resp = await client.post(
        "/api/v1/auth/register",
        json={"user_name": f"u{uuid.uuid4().hex[:6]}", "email": f"m{uuid.uuid4().hex[:6]}@example.com", "password": "123456"},
    )
    assert resp.status_code == 422
    assert any("verification_code" in str(item["loc"]) for item in resp.json()["detail"])