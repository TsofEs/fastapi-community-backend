import asyncio
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager
from arq import create_pool
from arq.connections import RedisSettings
import jwt

from app.api.v1 import router as v1_router
from app.workers.like_sync_worker import sync_worker
from app.core.redis_client import redis_client
from app.core.config import settings
from app.exceptions import AppException

# 定义生命周期管理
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


# --------全局异常处理--------
# 签名过期异常
@app.exception_handler(jwt.ExpiredSignatureError)
async def expired_signature_handler(request, exc: jwt.ExpiredSignatureError):
    return JSONResponse(
        status_code=401,
        content={
            "message": "认证失败",
            "code": "Token_Expired"}
    )
# 签名无效异常
@app.exception_handler(jwt.PyJWTError)
async def pyjwt_error_handler(request, exc: jwt.PyJWTError):
    return JSONResponse(
        status_code=401,
        content={
            "message": "认证失败",
            "code": "Token_Invalid"}
    )

# 处理 app 业务异常
@app.exception_handler(AppException)
async def app_exception_handler(request, exc: AppException):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "message": exc.message,
            "code": exc.code
        }
    )

# 处理意外异常
@app.exception_handler(Exception)
async def exception_handler(request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={
            "message": "服务器错误!",
            "code": "Internal Server Error"}
    )


# --------路由--------
@app.get("/")
async def root():
    return {"message": "Hello, world"}

@app.get("/health")
async def health():
    return {"status": "ok"}




