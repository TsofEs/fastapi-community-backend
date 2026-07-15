from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

from app.api.v1 import router as v1_router

app = FastAPI(title="Community Backend API", version="0.0.1", swagger_ui_parameters={"persistAuthorization": True})

app.include_router(v1_router, prefix="/api")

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