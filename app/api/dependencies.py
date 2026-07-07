import jwt
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer

from app.models.user import AccountStatus
from app.core import database, security
from app.services import user_service


oauth2scheme = OAuth2PasswordBearer(tokenUrl="auth/login")

async def get_current_user(token: str = Depends(oauth2scheme), db: AsyncSession = Depends(database.get_db)):
    # 检查 token 是否有效
    try:
        payload = security.decode_access_token(token)
        user_id_str = payload.get("sub")
        # 检查解码后信息是否正常
        if user_id_str is None:
            raise HTTPException(status_code=401, detail="Invalid token")
        user_id = int(user_id_str)
    except (jwt.PyJWTError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid token")
    
    user = await user_service.get_user_by_id(db, user_id)
    # 检查用户是否存在
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid token")
    
    # 检查用户状态
    if user.status != AccountStatus.ACTIVE:
        raise HTTPException(status_code=401, detail="Account disabled")
    
    return user