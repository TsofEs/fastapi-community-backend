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
    db_pool_size: int = 5    # 数据库常驻连接池大小
    db_max_overflow: int = 10    # 数据库连接池占满临时最大溢出连接数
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

    # 邮件配置
    smtp_host: str = Field(..., alias="SMTP_HOST")
    smtp_port: int = Field(..., alias="SMTP_PORT")
    smtp_sender: str = Field(..., alias="SMTP_SENDER")
    smtp_password: str = Field(..., alias="SMTP_PASSWORD")

    # 热门贴排行榜配置
    hot_zset_key: str = "hot:posts"                  # 热度 ZSET Key
    hot_dirty_prefix: str = "hot:dirty:"             # 待重算标记前缀
    hot_weight_comment: float = 5.0                  # 评论权重
    hot_weight_bookmark: float = 3.0                 # 收藏权重
    hot_weight_like: float = 2.0                     # 点赞权重
    hot_weight_view: float = 1.0                     # 浏览权重（作用于 log1p(views)）
    hot_decay_half_life_hours: float = 72.0          # 时间衰减半衰期（小时）
    hot_dirty_ttl_seconds: int = 86400               # 脏标记 TTL（秒）
    hot_scan_batch: int = 200                        # SCAN 每批数量
    hot_rebuild_batch_size: int = 500                # 全量重建每批帖子数
    hot_page_max_limit: int = 100                    # 单页最大条数    

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"
    
    @property
    def is_development(self) -> bool:
        return self.app_env in ["local", "development"]
    
    model_config = SettingsConfigDict(
        env_file=".env",
        populate_by_name=True,
        env_file_encoding="utf-8",
        case_sensitive=False
    )

settings = Settings()