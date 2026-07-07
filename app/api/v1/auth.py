from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import APIRouter, Depends, HTTPException

from app.models.user import User
from app.schemas import user_schema
from app.core import database, security
from app.services import user_service
from app.api import dependencies

router = APIRouter(prefix="/auth", tags=["authentication"])

@router.post("/register", response_model=user_schema.CreateResponse)
async def register(user_in: user_schema.UserCreate, db: AsyncSession = Depends(database.get_db)):
    try:
        user = await user_service.create_user(db, user_in)
        return user
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    
@router.post("/login", response_model=user_schema.LoginResponse)
async def login(user_in: user_schema.UserLogin, db: AsyncSession = Depends(database.get_db)):
    try:
        user = await user_service.authenticate_user(db, user_in)
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))
    access_token = security.create_access_token(data={"sub": str(user.id)})
    return {"access_token": access_token, "token_type": "bearer"}

@router.get("/me", response_model=user_schema.UserInfo)
async def get_current_user_info(current_user: User = Depends(dependencies.get_current_user)):
    return current_user