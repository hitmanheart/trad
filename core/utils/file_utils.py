import logging
import os

logger = logging.getLogger(__name__)


def create_directory(directory_path):
    """创建目录

    Args:
        directory_path (str): 目录路径

    Returns:
        bool: 是否创建成功
    """
    try:
        os.makedirs(directory_path, exist_ok=True)
        logger.info(f"目录创建成功: {directory_path}")
        return True
    except Exception as e:
        logger.error(f"目录创建失败: {e}")
        return False
