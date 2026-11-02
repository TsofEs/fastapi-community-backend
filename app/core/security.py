import jwt, hashlib, uuid, secrets

from datetime import datetime, timedelta, timezone
from passlib.context import CryptContext

from fastapi.security import OAuth2PasswordBearer

from app.core import config

# 慢速自适应密码哈希，自动加盐
pwd_context = CryptContext(schemes=["bcrypt_sha256"], deprecated="auto")

#oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login")

def hash_password(password: str) -> str:
    return pwd_context.hash(password)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

# 创建 refresh_token 哈希值，快速通用加密哈希方式
def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode('utf-8')).hexdigest()

# 创建包含签发时间、过期时间、jti 字段的 token
def generate_access_token(user_id: int, token_version: int, expires_delta: timedelta | None = None) -> str:
    
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=config.settings.access_token_expire_minutes))
    jti = uuid.uuid4()
    to_encode = {"sub": str(user_id), "exp": expire, "iat": now, "jti": str(jti), "token_version": token_version}
    return jwt.encode(to_encode, config.settings.secret_key, algorithm=config.settings.algorithm)

def decode_access_token(token: str) -> dict:
    return jwt.decode(token, config.settings.secret_key, algorithms=[config.settings.algorithm])
def decode_refresh_token(refresh_token: str) -> dict:
    return jwt.decode(refresh_token, config.settings.secret_key, algorithms=[config.settings.algorithm])

# 创建refresh_token
def generate_refresh_token(user_id: int, expires_delta: timedelta | None = None) -> str:
    
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(days=config.settings.refresh_token_expire_days))
    jti = secrets.token_urlsafe(32)
    to_encode = {"sub": str(user_id), "exp": expire, "jti": jti}
    return jwt.encode(to_encode, config.settings.secret_key, algorithm=config.settings.algorithm)
"""
# 创建 access_token 及 refresh_token
def generate_tokens(user_id: int, expires_delta: timedelta | None = None) -> dict:
    access_token = generate_access_token(user_id, expires_delta)
    refresh_token = generate_refresh_token(user_id, expires_delta)
    return access_token, refresh_token
"""