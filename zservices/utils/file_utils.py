"""文件工具模块"""

import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def create_directory(directory_path: str) -> bool:
    """创建目录，如果目录已存在则不执行任何操作
    Args:
        directory_path: 要创建的目录路径
    Returns:
        如果目录成功创建或已存在，则返回True，否则返回False
    """
    try:
        Path(directory_path).mkdir(parents=True, exist_ok=True)
        logger.info("目录已成功创建或已存在: %s", directory_path)
        return True
    except OSError as e:
        logger.error("创建目录失败: %s, 错误: %s", directory_path, e)
        return False
    except Exception:
        logger.exception("创建目录时发生未知错误: %s", directory_path)
        return False


# 导出接口
__all__ = ["create_directory"]
