# 社区论坛 API 服务

一个基于FaseAPI + PostgreSQL + REDIS 的社区论坛后端系统。支持发贴、查看贴子、关键字搜索、评论、点赞、收藏、推送、热门贴等功能。

## 技术栈

- FastAPI
- PostgreSQL 16
- Redis 7
- SQLAlchemy 2.x（异步）
- Alembic
- Docker / Docker Compose
- Pydantic

## 快速开始（生产环境）

### 1. 环境准备

- Docker (建议 24+)
- Docker Compose (V2)

### 2. 配置文件

复制环境变量模板并填入真实值 ：

```bash
cp .env.example .env
```
.env 中至少需要配置：
1. App Config
- APP_NAME
- APP_ENV
- APP_DEBUG

2. Database
- POSTGRES_USER
- POSTGRES_PASSWORD
- POSTGRES_DB
- DATABASE_URL

3. Redis
- REDIS_URL

4. JWT
- SECRET_KEY
- ALGORITHM
- ACCESS_TOKEN_EXPIRE_MINUTES
- REFRESH_TOKEN_EXPIRE_DAYS

5. Feed
- FEED_PUSH_THRESHOLD
- FEED_MAX_LENGTH
- FEED_PAGE_SIZE

6. SDK
- COS_SECRET_ID
- COS_SECRET_KEY
- COS_REGION
- COS_BUCKET

### 3. 启动服务

```bash
docker compose up --build -d
# 初始化数据库
docker compose exec app python scripts/init.py
```

### 4. 验证服务

1. 健康检查
```bash
curl http://localhost:8000/health
```
2. 查看容量状态
```bash
docker compose ps
```
访问 http://localhost:8000/docs 查看API文档。

### 5. 停止并清理

```bash
docker compose down
```

## 开发环境

### 1. 创建虚拟环境
```bash
conda create -n community-backend python=3.12
conda activate community-backend
```
### 2. 安装依赖
```bash
pip install -r requirements.txt
```
### 3. 启动服务（本地 PostgreSQL + Redis）
```bash
uvicorn app.main:app --reload
```

## API 文档
启动服务后访问：
- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

## 核心接口

| 方法 | 路径 | 功能 | 认证 |
| ---- | ---- | --- | ---  |
| POST | /auth/register | 用户注册 | X |
| POST | /auth/login | 用户登录 | X |
| POST | /auth/refresh | 刷新令牌 | X |
| POST | /auth/logout | 用户登出 | V |
| GET | /auth/me | 获取当前用户信息 | V |
| POST | /posts/ | 创建文章 | V |
| GET | /posts/ | 获取文章列表（分页+关键字搜索） | X |
| GET | /posts/hot | 获取热门文章列表 | X |
| GET | /posts/single/{post_id} | 获取文章详情 | X |
| PUT | /posts/single/{post_id} | 更新笔记 | V |
| DELETE | /posts/author/{post_id} | 作者删除文章 | V |
| DELETE | /posts/admin/{post_id} | 管理员删除文章 | V |
| PUT | /posts/admin/restore/{post_id} | 管理员恢复文章 | V |
| PATCH | /posts/admin/{post_id}/essence | 管理员设置精华文章 | V |
| PATCH | /posts/admin/{post_id}/pin | 管理员设置置顶文章 | V |
| POST | /posts/single/{post_id}/comments/ | 创建评论 | V |
| GET | /posts/single/{post_id}/comments/ | 获取评论列表 | X |
| PUT | /posts/single/{post_id}/comments/{comment_id} | 更新评论 | V |
| DELETE | /posts/single/{post_id}/comments/{comment_id} | 删除评论 | V |
| GET | /messages/notifications/ | 获取通知列表 | V |
| GET | /messages/notifications/unread/ | 获取未读通知列表 | V |
| PATCH | /messages/notifications/{notif_id}/read | 标记通知为已读 | V |
| PATCH | /messages/notifications/read-all | 标记所有通知为已读 | V |
| DELETE | /messages/notifications/{notif_id} | 删除通知 | V |
| DELETE | /messages/notifications/ | 删除所有通知 | V |
| DELETE | /posts/single/{post_id}/comments/admin/{comment_id} | 管理员隐藏评论 | V
| PUT | /posts/single/{post_id}/comments/admin/{comment_id} | 管理员取消隐藏评论 | V
| POST | /interactions/likes/posts/{post_id} | 点赞文章 | V |
| DELETE | /interactions/likes/posts/{post_id} | 取消点赞文章 | V |
| POST | /interactions/likes/comments/{comment_id} | 点赞评论 | V |
| DELETE | /interactions/likes/comments/{comment_id} | 取消点赞评论 | V |
| POST | /interactions/follow/{following_id} | 关注用户 | V |
| DELETE | /interactions/follow/{following_id} | 取消关注用户 | V |
| POST | /interactions/bookmarks/posts/{post_id} | 收藏文章 | V |
| DELETE | /interactions/bookmarks/posts/{post_id} | 取消收藏文章 | V |
| GET | /interactions/followings/{user_id} | 获取关注列表 | V |
| GET | /interactions/followers/{user_id} | 获取粉丝列表 | V |
| GET | /feed/ | 获取动态列表 | V |
| GET | /health | 健康检查 | X |

## 测试

```bash
# 安装测试依赖
pip install pytest httpx pytest-asyncio

# 运行所有测试
pytest tests/ -v

# 运行特定测试文件
pytest tests/test_user.py -v

# 显示 print 输出
pytest tests/ -v -s
```
## 常见问题

### 1. 健康检查失败
- 确认 Redis 已启动： sudo service redis-server start
- 确认 PostgreSQL 已启动： sudo systemctl start postgresql
- 确认 /health 接口已实现

### 2. 端口冲突
```bash
sudo lsof -i :5432
sudo lsof -i :6379
sudo lsof -i :8000
```

### 3. 数据库迁移

```bash
alembic revision --autogenerate -m "描述"
alembic upgrade head
```


```

## 目录结构

community-backend/
├── app/
│   ├── api/v1/
│   ├── core/
│   ├── models/
│   ├── repositories/
│   ├── schemas/
│   ├── services/
│   ├── utils/
|   ├── workers/
|   ├── scripts/
|   ├── exceptions
│   └── main.py
├── tests/
├── alembic/
├── docker-compose.yml
├── Dockerfile
├── .env.example
├── requirements.txt
└── README.md


## 许可证

MIT