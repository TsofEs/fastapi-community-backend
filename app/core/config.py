from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    # 应用配置
    app_name: str = Field(..., alias="APP_NAME")
    app_env: str = Field(..., alias="APP_ENV")
    app_debug: bool = Field(..., alias="APP_DEBUG")
    # DATABASE
    postgres_user: str = Field(..., alias="POSTGRES_USER")
    postgres_password: str = Field(..., alias="POSTGRES_PASSWORD")
    postgres_db: str = Field(..., alias="POSTGRES_DB")
    postgres_url: str = Field(..., alias="POSTGRES_URL")

    # REDIS
    redis_url: str = Field(..., alias="REDIS_URL")

    # SECURITY
    secret_key: str = Field(..., alias="SECRET_KEY")
    algorithm: str = Field("HS256", alias="ALGORITHM")
    access_token_expire_minutes: int = Field(15, alias="ACCESS_TOKEN_EXPIRE_MINUTES")
    refresh_token_expire_days: int = Field(7, alias="REFRESH_TOKEN_EXPIRE_DAYS")

    # 数据库配置
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_pool_pre_ping: bool = True
    db_echo: bool = True
    redis_max_connections: int = 10

    # FEED 流配置
    feed_push_threshold: int = Field(..., alias="FEED_PUSH_THRESHOLD")
    feed_max_length: int = Field(..., alias="FEED_MAX_LENGTH")
    feed_page_size: int = Field(..., alias="FEED_PAGE_SIZE")

    # SDK 配置
    cos_secret_id: str = Field(..., alias="COS_SECRET_ID")
    cos_secret_key: str = Field(..., alias="COS_SECRET_KEY")
    cos_region: str = Field(..., alias="COS_REGION")
    cos_bucket: str = Field(..., alias="COS_BUCKET")
    

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"
    
    @property
    def is_development(self) -> bool:
        return self.app_env in ["local", "development"]
    
    model_config = SettingsConfigDict(
        env_file=".env",
        pupolate_by_name=True,
        env_file_encoding="utf-8",
        case_sensitive=False
    )

settings = Settings()