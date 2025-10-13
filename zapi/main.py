"""Main FastAPI application for zapi layer."""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from zapi.endpoints import evolution

app = FastAPI(
    title="Trading System API",
    description="API for managing and monitoring trading strategies and their evolution.",
    version="1.0.0",
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """全局异常处理"""
    return JSONResponse(
        status_code=500,
        content={"detail": f"Internal server error: {exc!s}"},
    )


@app.get("/")
def read_root():
    return {"message": "Welcome to the Trading System API"}


# 注册路由，避免重复添加前缀，因为evolution.router已经定义了prefix="/api/v1"
app.include_router(evolution.router)
