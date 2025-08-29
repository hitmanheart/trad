import json
import os
from typing import Dict, Any

from utils.log_config import get_logger

logger = get_logger(__name__)

# 默认配置文件路径
DEFAULT_CONFIG_PATH = os.path.join(os.path.dirname(__file__), '..', 'config', 'config.json')

def load_config(config_path: str = None) -> Dict[str, Any]:
    """
    加载并解析JSON配置文件。

    Args:
        config_path (str, optional): 配置文件的路径. 如果未提供, 则使用默认路径。

    Returns:
        Dict[str, Any]: 解析后的配置字典。

    Raises:
        FileNotFoundError: 如果找不到配置文件。
        json.JSONDecodeError: 如果配置文件格式无效。
    """
    if config_path is None:
        config_path = DEFAULT_CONFIG_PATH

    logger.info(f"从 {config_path} 加载配置...")

    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            config = json.load(f)
        logger.info("配置加载成功。")
        return config
    except FileNotFoundError:
        logger.error(f"错误: 配置文件未找到于 '{config_path}'")
        raise
    except json.JSONDecodeError as e:
        logger.error(f"错误: 解析配置文件 '{config_path}' 失败: {e}")
        raise
    except Exception as e:
        logger.error(f"加载配置时发生未知错误: {e}")
        raise