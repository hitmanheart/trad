"""Main FastAPI application for zapi layer."""

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from zapi.adapters.mongo_persistence import EvolutionDatabaseUnavailableError
from zapi.endpoints import evolution
from zinfra.di.bootstrap import get_container
from zinfra.logging import configure_logging, get_logger

configure_logging()
logger = get_logger(__name__)
evolution.register_evolution_api_dependencies(get_container())

app = FastAPI(
    title="Trading System API",
    description="API for managing and monitoring trading strategies and their evolution.",
    version="1.0.0",
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """全局异常处理"""
    logger.error("FastAPI unhandled exception path=%s error=%s", request.url.path, exc, exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"detail": f"Internal server error: {exc!s}"},
    )


@app.get("/")
def read_root() -> dict[str, str]:
    return {"message": "Welcome to the Trading System API"}


@app.get("/health")
def health_check() -> dict[str, str]:
    """简单健康检查端点，用于容器健康检测。

    返回HTTP 200以及基本信息，避免因后端依赖不可用导致容器标记为不健康。
    后续可扩展为检查数据库、缓存、外部服务等。
    """
    return {"status": "ok", "version": "1.0.0"}


@app.get("/readyz")
def readiness_check() -> dict[str, str]:
    """Readiness for the Evolution API's direct MongoDB dependency."""
    try:
        evolution.get_db_adapter().ping()
    except EvolutionDatabaseUnavailableError as exc:
        logger.warning("Evolution API readiness failed: MongoDB unavailable")
        raise HTTPException(status_code=503, detail="Evolution database unavailable") from exc
    return {"status": "ready", "dependency": "mongodb"}


# 注册路由，避免重复添加前缀，因为evolution.router已经定义了prefix="/api/v1"
app.include_router(evolution.router)
