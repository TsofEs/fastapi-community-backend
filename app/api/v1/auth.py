from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm

from app.models.user import User
from app.schemas import user_schema
from app.core import database, security
from app.repositories.user_repo import UserRepository
from app.services.user_service import UserService
from app.api import dependencies

router = APIRouter(prefix="/auth", tags=["authentication"])

user_service = UserService(user_repo=UserRepository())
@router.post("/register", response_model=user_schema.CreateResponse)
async def register(user_in: user_schema.UserCreate, db: AsyncSession = Depends(database.get_db)):
    try:
        user = await user_service.create_user(db, user_in)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return user
    
@router.post("/login", response_model=user_schema.LoginResponse)
async def login(form_data: OAuth2PasswordRequestForm = Depends(), db: AsyncSession = Depends(database.get_db)):
    user_in = user_schema.UserLogin(identifier=form_data.username, password=form_data.password)
    try:
        user = await user_service.authenticate_user(db, user_in)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))
    access_token, refresh_token = await user_service.create_user_session(db, user)
    return {"access_token": access_token, "refresh_token": refresh_token, "token_type": "bearer"}

@router.get("/me")
async def get_current_user_info(current_user: User = Depends(dependencies.get_current_user), token: str = Depends(dependencies.oauth2scheme)):
    return current_user, token

# refresh令牌轮换
@router.post("/refresh", response_model=user_schema.LoginResponse)
async def refresh(request: user_schema.RefreshRequest, db: AsyncSession = Depends(database.get_db)):
    try:
        new_access_token, new_refresh_token = await user_service.renew_refresh_token(db, request.refresh_token)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(e))
    return {"access_token": new_access_token, "refresh_token": new_refresh_token, "token_type": "bearer"}

# 用户退出登录
@router.post("/logout")
async def logout(request: user_schema.LogoutRequest, db: AsyncSession = Depends(database.get_db)):
    if request.access_token or request.refresh_token:
        await user_service.logout(db, request.access_token, request.refresh_token)

    return {"message": "Logged out successfully"}
    