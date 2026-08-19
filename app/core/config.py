from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    # 应用配置
    app_name: str = Field(..., env="APP_NAME")
    app_env: str = Field(..., env="APP_ENV")
    app_debug: bool = Field(..., env="APP_DEBUG")
    # DATABASE
    postgres_user: str = Field(..., env="POSTGRES_USER")
    postgres_password: str = Field(..., env="POSTGRES_PASSWORD")
    postgres_db: str = Field(..., env="POSTGRES_DB")
    postgres_url: str = Field(..., env="POSTGRES_URL")

    # REDIS
    redis_url: str = Field(..., env="REDIS_URL")

    # SECURITY
    secret_key: str = Field(..., env="SECRET_KEY")
    algorithm: str = Field("HS256", env="ALGORITHM")
    access_token_expire_minutes: int = Field(15, env="ACCESS_TOKEN_EXPIRE_MINUTES")
    refresh_token_expire_days: int = Field(7, env="REFRESH_TOKEN_EXPIRE_DAYS")

    # 数据库配置
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_pool_pre_ping: bool = True
    db_echo: bool = True
    redis_max_connections: int = 10

    # FEED 流配置
    feed_push_threshold: int = Field(..., env="FEED_PUSH_THRESHOLD")
    feed_max_length: int = Field(..., env="FEED_MAX_LENGTH")
    feed_page_size: int = Field(..., env="FEED_PAGE_SIZE")

    # SDK 配置
    cos_secret_id: str = Field(..., env="COS_SECRET_ID")
    cos_secret_key: str = Field(..., env="COS_SECRET_KEY")
    cos_region: str = Field(..., env="COS_REGION")
    cos_bucket: str = Field(..., env="COS_BUCKET")
    

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"
    
    @property
    def is_development(self) -> bool:
        return self.app_env in ["local", "development"]
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False
    )

settings = Settings()