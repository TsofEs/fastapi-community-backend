import asyncio
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.openapi.utils import get_openapi
from contextlib import asynccontextmanager
from arq import create_pool
from arq.connections import RedisSettings

from app.api.v1 import router as v1_router
from app.workers.like_sync_worker import sync_worker
from app.core.redis_client import redis_client
from app.core.config import settings
from app.exceptions import AppException

@asynccontextmanager
async def lifespan(app: FastAPI):
    # 创建时执行，创建并启动后台任务
    task = asyncio.create_task(sync_worker(redis_client))

    # 创建 ARQ 连接池
    arq_pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    app.state.arq_pool = arq_pool

    yield

    # 关闭时执行，添加清理逻辑
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass # 静默处理异常

    # 关闭 ARQ 连接池
    await arq_pool.aclose()

app = FastAPI(title="Community Backend API", version="0.0.1", swagger_ui_parameters={"persistAuthorization": True}, lifespan=lifespan)

app.include_router(v1_router, prefix="/api")

# 处理 app 业务异常
@app.exception_handler(AppException)
async def app_exception_handler(request, exc: AppException):
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail}
    )

# 处理意外异常
@app.exception_handler(Exception)
async def exception_handler(request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal Server Error"}
    )

@app.get("/")
async def root():
    return {"message": "Hello, world"}

@app.get("/health")
async def health():
    return {"status": "ok"}



"""
# 自定义 OpenAPI 的安全方案
def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    openapi_schema = get_openapi(
        title=app.title,
        version=app.version,
        routes=app.routes,
    )

    # 添加一个安全方案
    openapi_schema["components"]["securitySchemes"] = {
        "BearerAuth": {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "JWT"
        }
    }

    # 将安全方案应用到所有路径
    for path in openapi_schema["paths"].values():
        for method in path.values():
            method.setdefault("security", []).append({"BearerAuth": []})

    app.openapi_schema = openapi_schema
    return app.openapi_schema

app.openapi = custom_openapi

"""

