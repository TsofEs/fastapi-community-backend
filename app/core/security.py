import jwt
from datetime import datetime, timedelta, timezone
from passlib.context import CryptContext

from fastapi.security import OAuth2PasswordBearer

from app.core import config

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login")

def hash_password(password: str) -> str:
    return pwd_context.hash(password)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(minutes=config.settings.access_token_expire_minutes))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, config.settings.secret_key, algorithm=config.settings.algorithm)

def decode_access_token(token: str) -> dict:
    return jwt.decode(token, config.settings.secret_key, algorithms=[config.settings.algorithm])