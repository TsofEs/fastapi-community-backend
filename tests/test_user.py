import pytest, pytest_asyncio

from app.services.user_service import create_user
from app.schemas.user_schema import UserCreate
@pytest.mark.asyncio
async def test_register(db_session):
    """ 测试用户注册 """
    user = await create_user(db_session, UserCreate(user_name="new_user", email="new_user@example.com", password="password1234"))
    assert user.user_name == "new_user"
    assert user.email == "new_user@example.com"