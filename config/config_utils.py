import json
import logging
import os
from typing import Any

from .config_validator import ConfigValidator

# 使用统一配置系统 v2
from .unified_config_v2 import get_config_value, get_unified_config

logger = logging.getLogger(__name__)


def load_env() -> dict[str, Any]:
    """
    加载环境配置，兼容原 env_loader 接口
    
    Returns:
        dict: 包含环境配置的字典，结构与原 env_loader 兼容
    """
    try:
        # 从统一配置系统获取配置
        config = get_unified_config()
        
        # 构建与原 env_loader 兼容的配置结构
        env_config = {
            # 系统配置
            "LOG_LEVEL": config.system.log_level,
            "TZ": config.system.timezone,
            "PYTHONUNBUFFERED": str(config.system.python_unbuffered),
            "RANDOM_SEED": str(config.system.random_seed),
            
            # 数据源配置
            "TUSHARE_TOKEN": config.data_sources.tushare.get("token", ""),
            "TUSHARE_RATE_LIMIT": str(config.data_sources.tushare.get("rate_limit", 1000)),
            
            # 数据库配置
            "MONGO_HOST": config.mongodb.host,
            "MONGO_PORT": str(config.mongodb.port),
            "MONGO_DATABASE": config.mongodb.database,
            "MONGO_USERNAME": config.mongodb.username or "",
            "MONGO_PASSWORD": config.mongodb.password or "",
            
            # Redis配置
            "REDIS_HOST": config.redis.host,
            "REDIS_PORT": str(config.redis.port),
            "REDIS_DB": str(config.redis.db),
            "REDIS_PASSWORD": config.redis.password or "",
            
            # 路径配置
            "MODEL_SAVE_PATH": config.model_save_path,
            "DATA_CACHE_PATH": config.data_cache_path,
            
            # 训练配置
            "TRAINING_EPOCHS": str(config.training.epochs),
            "BATCH_SIZE": str(config.training.batch_size),
            "LEARNING_RATE": str(config.training.learning_rate),
        }
        
        # 添加其他配置项
        if hasattr(config, 'fund_behavior'):
            env_config["FUND_BEHAVIOR"] = json.dumps(config.fund_behavior)
        
        # 添加股票池配置路径
        stock_pool_config_path = get_config_value(
            "stock_pool_config_path", "config/stock_pool_config.json"
        )
        env_config["STOCK_POOL_CONFIG_PATH"] = stock_pool_config_path
        
        return env_config
        
    except Exception as e:
        logger.error(f"从统一配置系统加载环境配置失败: {e}")
        return {}


def load_config(config_file: str = "config/config.json") -> dict[str, Any]:
    """
    加载、验证并返回配置。
    如果配置文件不存在，会尝试从统一配置系统加载并创建一个默认的。
    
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
        logger.warning(f"配置文件 '{config_file}' 不存在。将尝试从统一配置系统创建默认配置。")
        env_config = load_env()  # 使用新的 load_env 函数
        
        # 定义默认结构
        default_config = {
            "global": {
                "data_path": env_config.get("DATA_CACHE_PATH", "data/"),
                "log_level": env_config.get("LOG_LEVEL", "INFO"),
            },
            "api_keys": {
                "tushare": env_config.get("TUSHARE_TOKEN", ""),
            },
            "database": {
                "mongodb": {
                    "host": env_config.get("MONGO_HOST", "localhost"),
                    "port": int(env_config.get("MONGO_PORT", "27017")),
                    "database": env_config.get("MONGO_DATABASE", "trading_system"),
                },
                "redis": {
                    "host": env_config.get("REDIS_HOST", "localhost"),
                    "port": int(env_config.get("REDIS_PORT", "6379")),
                    "db": int(env_config.get("REDIS_DB", "0")),
                }
            }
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

    # 验证配置
    validator = ConfigValidator()
    is_valid, errors = validator.validate_all_configs(config)
    if not is_valid:
        for error in errors:
            logger.error(f"配置错误: {error}")
        logger.error("配置验证失败。请检查错误日志。")
        raise ValueError("配置无效。")

    logger.info("配置加载并验证成功。")
    return config


def save_config(config_data: dict[str, Any], config_file: str = "config/config.json") -> bool:
    """
    将配置字典保存到JSON文件。
    
    Args:
        config_data (dict): 要保存的配置数据。
        config_file (str): 目标配置文件路径。
        
    Returns:
        bool: 保存成功返回True，否则返回False。
    """
    try:
        # 确保目录存在
        os.makedirs(os.path.dirname(config_file), exist_ok=True)
        with open(config_file, "w", encoding="utf-8") as f:
            json.dump(config_data, f, ensure_ascii=False, indent=4)
        logger.info(f"配置文件已成功保存至: {config_file}")
        return True
    except Exception as e:
        logger.error(f"保存配置文件至 '{config_file}' 失败: {e}")
        return False
