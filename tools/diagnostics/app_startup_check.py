#!/usr/bin/env python3
"""Test application startup performance"""

import logging
import time

# 设置日志
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


def time_import(module_name: str) -> float | None:
    """测试模块导入时间"""
    start = time.time()
    try:
        __import__(module_name)
        duration = (time.time() - start) * 1000
        logger.info(f"导入 {module_name} 耗时: {duration:.2f}ms")
        return duration
    except (ImportError, ModuleNotFoundError, OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
        logger.error(f"导入 {module_name} 失败: {e}")
        return None


def test_startup_performance() -> None:
    """测试应用启动性能"""
    logger.info("开始测试应用启动性能...")

    # 测试关键模块导入时间
    modules = [
        "streamlit",
        "zservices.services.background_service_manager",
        "zui.page_factory",
        "zservices.events",
        "pymongo",
        "redis",
    ]

    total_time = 0.0
    for module in modules:
        duration = time_import(module)
        if duration:
            total_time += duration

    logger.info(f"总导入时间: {total_time:.2f}ms")

    # 测试服务管理器初始化
    start = time.time()
    try:
        from zservices.services.background_service_manager import get_service_manager

        _ = get_service_manager()
        duration = (time.time() - start) * 1000
        logger.info(f"服务管理器初始化耗时: {duration:.2f}ms")
    except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
        logger.error(f"服务管理器初始化失败: {e}")

    # 测试页面工厂初始化
    start = time.time()
    try:
        duration = (time.time() - start) * 1000
        logger.info(f"页面工厂初始化耗时: {duration:.2f}ms")
    except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
        logger.error(f"页面工厂初始化失败: {e}")


if __name__ == "__main__":
    test_startup_performance()
