import logging
import os
import time

from datetime import datetime

import uvicorn

from fastapi import FastAPI

# 配置日志
LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")
logging.basicConfig(
    level=LOG_LEVEL,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[logging.FileHandler("logs/app.log"), logging.StreamHandler()],
)
logger = logging.getLogger("health_check")

# 创建FastAPI应用
app = FastAPI(title="Trading System API", version="1.0")

# 应用启动时间
START_TIME = time.time()


@app.get("/health")
async def health():
    """健康检查端点"""
    uptime = time.time() - START_TIME
    logger.info(f"Health check requested, uptime: {uptime:.2f} seconds")
    return {"status": "ok", "timestamp": datetime.now().isoformat(), "uptime_seconds": uptime, "version": "1.0"}


@app.get("/")
async def root():
    """根端点"""
    return {"message": "Welcome to Trading System API", "documentation": "/docs"}


import argparse

if __name__ == "__main__":
    # 解析命令行参数
    parser = argparse.ArgumentParser(description="Health check server for Trading System")
    parser.add_argument("--port", type=int, default=8000, help="Port to run the server on")
    args = parser.parse_args()

    logger.info(f"Starting health check server on port {args.port}")
    uvicorn.run(app, host="0.0.0.0", port=args.port)
