import jwt
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordBearer
from arq import ArqRedis
from qcloud_cos import CosS3Client
from typing import Optional

from app.models.user import AccountStatus
from app.core import database, security
from app.repositories.user_repo import UserRepository
from app.services.user_service import UserService
from app.utils.cos_client import get_cos_client


oauth2scheme = OAuth2PasswordBearer(tokenUrl="api/v1/auth/login", auto_error=False)
user_service = UserService(user_repo=UserRepository())
async def get_current_user(token: str = Depends(oauth2scheme), db: AsyncSession = Depends(database.get_db)):
    # 检查 token 是否有效
    try:
        payload = security.decode_access_token(token)

    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail={"message": "Authentication failed", "code": "Token_Expired"})
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail={"message": "Authentication failed", "code": "Token_Invalid"})
    user_id_str = payload.get("sub")
    token_jti = payload.get("jti")
    token_version = payload.get("token_version")
    # 检查解码后信息是否正常
    if not user_id_str or not token_jti or token_version is None:
        raise HTTPException(status_code=401, detail={"message": "Authentication failed", "code": "Token_Invalid"})
    user_id = int(user_id_str)
    
    user = await user_service.get_user(db, user_id, by="id")
    # 检查用户是否存在
    if user is None:
        raise HTTPException(status_code=401, detail={"message": "Authentication failed", "code": "Token_Invalid"})
    # 检查 token 黑名单
    if await user_service.is_blacklisted(token_jti):
        raise HTTPException(status_code=401, detail={"message": "Authentication failed", "code": "Token_Revoked"})
    # 检查 token 版本
    if user.token_version != int(token_version):#not await user_service.check_token_version(db, user_id, token_version):
        raise HTTPException(status_code=401, detail={"message": "Authentication failed", "code": "Token_Revoked"})
    # 检查账户状态
    if user.status != AccountStatus.ACTIVE:
        raise HTTPException(status_code=401, detail={"message": "Authentication failed", "code": "Account_Disabled"})
    
    return user

# 可选登录状态
async def get_current_user_optional(token: Optional[str] = Depends(oauth2scheme), db: AsyncSession = Depends(database.get_db)):
    try:
        return await get_current_user(token, db)
    except Exception:
        return None

# 定义 ARQ 连接池依赖
async def get_arq_pool(request: Request) -> ArqRedis:
    return request.app.state.arq_pool

# 定义 COS 客户端实例依赖注入
async def get_cos_client_dep() -> CosS3Client:
    return get_cos_client()