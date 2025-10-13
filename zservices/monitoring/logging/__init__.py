#!/usr/bin/env python3
"""日志模块

提供统一的日志接口。
"""

import logging
import sys


def get_logger(name: str, level: str | None = None) -> logging.Logger:
    """获取日志记录器
    Args:
        name: 日志记录器名称
        level: 日志级别, 可选。 DEBUG, INFO, WARNING, ERROR, CRITICAL

    Returns:
        配置好的日志记录器

    """
    logger = logging.getLogger(name)

    if not logger.handlers:
        # 创建控制台处理器
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)

        # 创建格式化器
        formatter = logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
        console_handler.setFormatter(formatter)

        # 添加处理器到日志记录器
        logger.addHandler(console_handler)
        logger.setLevel(logging.INFO)

    # 设置日志级别
    if level:
        numeric_level = getattr(logging, level.upper(), None)
        if isinstance(numeric_level, int):
            logger.setLevel(numeric_level)

    return logger


__all__ = ["get_logger"]
