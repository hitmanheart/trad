import json
import logging
import os

from typing import Any, Dict

# Assuming config_validator and env_loader are in the same package.
from .config_validator import ConfigValidator
from .env_loader import load_env

logger = logging.getLogger(__name__)


def load_config(config_file: str = "config/config.json") -> Dict[str, Any]:
    """
    加载、验证并返回配置。
    如果配置文件不存在，会尝试从环境变量加载并创建一个默认的。

    Args:
        config_file (str): 配置文件的路径。

    Returns:
        dict: 加载并验证后的配置字典。

    Raises:
        IOError: 如果无法创建默认配置文件。
        ValueError: 如果配置无效。
        json.JSONDecodeError: 如果JSON文件格式错误。
    """
    if not os.path.exists(config_file):
        logger.warning(f"配置文件 '{config_file}' 不存在。将尝试从环境变量创建默认配置。")

        env_config = load_env()  # Assumes load_env() returns a dict of env vars

        # Define a default structure
        default_config = {
            "global": {
                "data_path": env_config.get("DATA_PATH", "data/"),
                "log_level": env_config.get("LOG_LEVEL", "INFO"),
            },
            "api_keys": {"openai": env_config.get("OPENAI_API_KEY")},
        }

        if not save_config(default_config, config_file):
            raise OSError(f"无法创建默认配置文件于 '{config_file}'")

        config = default_config
    else:
        try:
            with open(config_file, encoding="utf-8") as f:
                config = json.load(f)
            logger.info(f"成功从 '{config_file}' 加载配置。")
        except json.JSONDecodeError as e:
            logger.error(f"解析配置文件 '{config_file}' 失败: {e}")
            raise
        except Exception as e:
            logger.error(f"读取配置文件 '{config_file}' 时发生未知错误: {e}")
            raise

    # Validate the configuration
    validator = ConfigValidator()
    is_valid, errors = validator.validate_all_configs(config)

    if not is_valid:
        for error in errors:
            logger.error(f"配置错误: {error}")
        logger.error("配置验证失败。请检查错误日志。")
        raise ValueError("配置无效。")

    # The current validator doesn't return a corrected config, so we can't compare.
    # This logic might need to be revisited if validation should correct the config.
    # logger.info("配置已被验证器更新，正在保存更改。")
    # save_config(validated_config, config_file)

    logger.info("配置加载并验证成功。")
    return config


def save_config(config_data: Dict[str, Any], config_file: str = "config/config.json") -> bool:
    """
    将配置字典保存到JSON文件。

    Args:
        config_data (dict): 要保存的配置数据。
        config_file (str): 目标配置文件路径。

    Returns:
        bool: 保存成功返回True，否则返回False。
    """
    try:
        # Ensure the directory exists before writing the file
        os.makedirs(os.path.dirname(config_file), exist_ok=True)
        with open(config_file, "w", encoding="utf-8") as f:
            json.dump(config_data, f, ensure_ascii=False, indent=4)
        logger.info(f"配置文件已成功保存至: {config_file}")
        return True
    except Exception as e:
        logger.error(f"保存配置文件至 '{config_file}' 失败: {e}")
        return False
