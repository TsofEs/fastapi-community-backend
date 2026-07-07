from fastapi import FastAPI

from app.api.v1 import router as v1_router

app = FastAPI(title="Community Backend API", version="0.0.1")

app.include_router(v1_router, prefix="/api")

@app.get("/")
async def root():
    return {"message": "Hello, world"}

@app.get("/health")
async def health():
    return {"status": "ok"}