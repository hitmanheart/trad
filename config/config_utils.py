import json
import os

from config.config_validator import ConfigValidator
from config.env_loader import config
from core.logging.log_config import get_logger

logger = get_logger(__name__)


def load_config():
    """加载并验证配置文件

    Returns:
        dict: 验证和修复后的配置字典
    """
    validator = ConfigValidator()
    is_valid, errors, validated_config = validator.validate_and_fix_config(config)

    if not is_valid:
        logger.error(f"配置验证失败: {errors}")
    else:
        logger.info("配置加载并验证成功")
    return validated_config


def save_config(config_data, config_file="config/config.json"):
    """保存配置文件

    Args:
        config_data (dict): 配置字典
        config_file (str): 配置文件路径
    """
    try:
        os.makedirs(os.path.dirname(config_file), exist_ok=True)
        with open(config_file, "w", encoding="utf-8") as f:
            json.dump(config_data, f, ensure_ascii=False, indent=4)
        logger.info(f"配置文件保存成功: {config_file}")
        return True
    except Exception as e:
        logger.error(f"配置文件保存失败: {e}")
        return False
