from pydantic import (
    BaseModel, 
    EmailStr, 
    field_validator, 
    Field, 
    field_serializer, 
    ConfigDict
)
from datetime import datetime
from typing import Optional

from app.models.user import UserRole, AccountStatus

# 创建用户数据模型
class UserCreate(BaseModel):
    user_name: str = Field(..., min_length=3, max_length=20)
    email: EmailStr = Field(..., max_length=200)
    verification_code: str = Field(..., min_length=6, max_length=6)
    password: str = Field(..., min_length=6)
    mobile_number: Optional[str] = Field(None, min_length=1, max_length=20)

    @field_validator('email')
    @classmethod
    def lower_email(cls, v:str) -> str:
        return v.lower().strip()
    
# 创建成功返回前端数据模型
class CreateResponse(BaseModel):
    id: int
    user_name: str
    email: EmailStr
    mobile_number: Optional[str]
    created_at: datetime

    # 允许从 ORM 对象转换
    model_config = ConfigDict(
        from_attributes=True
    )

# 登录数据模型
class UserLogin(BaseModel):
    identifier: str = Field(..., max_length=200, description="邮箱或用户名")
    password: str = Field(..., min_length=6)

# 登录成功返回前端数据模型
class LoginResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str


# 用户数据模型
class UserInfo(BaseModel):
    id: int
    user_name: str
    email: EmailStr
    mobile_number: Optional[str]
    avatar_key: Optional[str]
    role: UserRole
    status: AccountStatus
    followings_count: int
    followers_count: int
    posts_count: int
    bookmarks_count: int
    created_at: datetime

    # 允许从 ORM 模型转换
    model_config = ConfigDict(
        from_attributes=True
    )

    # datetime 序列化
    @field_serializer("created_at")
    def serialize_created_at(self, dt: datetime) -> str:
        return dt.isoformat()
    

# 刷新令牌请求数据模型
class RefreshRequest(BaseModel):
    refresh_token: str

# 退出登录请求数据模型
class LogoutRequest(BaseModel):
    access_token: Optional[str] = None
    refresh_token: Optional[str] = None

# 请求修改用户信息数据模型
class UpdateUser(BaseModel):
    user_name: Optional[str] = Field(None, min_length=3, max_length=20)
    email: Optional[EmailStr] = Field(None, max_length=200)
    mobile_number: Optional[str] = Field(None, min_length=1, max_length=20)

    # 邮箱字段转换成小写
    @field_validator('email')
    @classmethod
    def lower_email(cls, v:str) -> str:
        if v:
            return v.lower().strip()
    

