import logging
import os

logger = logging.getLogger(__name__)


def create_directory(directory_path: str) -> bool:
    """创建目录, 如果目录已存在则不执行任何操作.

    Args:
        directory_path (str): 要创建的目录路径.

    Returns:
        bool: 如果目录成功创建或已存在, 则返回True, 否则返回False.
    """
    try:
        os.makedirs(directory_path, exist_ok=True)
        logger.info(f"目录已成功创建或已存在: {directory_path}")
        return True
    except OSError as e:
        logger.error(f"创建目录失败: {directory_path}, 错误: {e}")
        return False
    except Exception as e:
        logger.error(f"创建目录时发生未知错误: {directory_path}, 错误: {e}")
        return False
