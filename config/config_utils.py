import json
import logging
import os
from collections.abc import Mapping
from urllib.parse import urlparse

from zinfra.config.mongo_settings import resolve_mongo_db_name, resolve_mongo_uri
from zinfra.config.redis_settings import resolve_redis_db, resolve_redis_host, resolve_redis_port
from zinfra.config.secret_provider import get_secret_provider

from .config_validator import ConfigValidator

# 使用统一配置系统 v2
from .unified_config_v2 import get_config_value, get_unified_config

logger = logging.getLogger(__name__)
CONFIG_UTILS_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def _mongo_host_port_from_uri(uri: str) -> tuple[str, int]:
    """Best-effort parse for mongodb:// URIs (single-host)."""
    parsed = urlparse(uri)
    netloc = parsed.netloc or parsed.path
    if "@" in netloc:
        netloc = netloc.split("@", 1)[1]
    hostport = netloc.split(",", 1)[0]
    if ":" in hostport:
        host, raw_port = hostport.rsplit(":", 1)
        try:
            return host, int(raw_port)
        except ValueError:
            return host, 27017
    return hostport, 27017


JsonDict = dict[str, object]


def _dict_or_empty(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def load_env() -> dict[str, str]:
    """加载环境配置，兼容原 env_loader 接口

    Returns:
        dict: 包含环境配置的字典，结构与原 env_loader 兼容

    """
    try:
        # 从统一配置系统获取配置
        config = get_unified_config()

        # 构建与原 env_loader 兼容的配置结构（SSOT：TRAD_*）
        mongo_uri = resolve_mongo_uri(
            default=f"mongodb://{config.mongodb.host}:{int(config.mongodb.port)}"
        )
        mongo_db_name = resolve_mongo_db_name(default=str(config.mongodb.database))
        redis_host = resolve_redis_host(default=str(config.redis.host))
        redis_port = resolve_redis_port(default=int(config.redis.port))
        redis_db = resolve_redis_db(default=int(config.redis.db))

        env_config = {
            # 系统配置
            "LOG_LEVEL": config.system.log_level,
            "TZ": config.system.timezone,
            "PYTHONUNBUFFERED": str(config.system.python_unbuffered),
            "RANDOM_SEED": str(config.system.random_seed),
            # 数据源配置
            "TUSHARE_TOKEN": get_secret_provider().get_optional("TUSHARE_TOKEN", default=""),
            "TUSHARE_RATE_LIMIT": str(config.data_sources.tushare.get("rate_limit", 1000)),
            # 数据库配置（SSOT：URI + db_name）
            "TRAD_MONGO_URI": mongo_uri,
            "TRAD_MONGO_DB_NAME": mongo_db_name,
            # Redis配置
            "TRAD_REDIS_HOST": redis_host,
            "TRAD_REDIS_PORT": str(redis_port),
            "TRAD_REDIS_DB": str(redis_db),
            # 路径配置
            "MODEL_SAVE_PATH": config.model_save_path,
            "DATA_CACHE_PATH": config.data_cache_path,
            # 训练配置
            "TRAINING_EPOCHS": str(config.training.epochs),
            "BATCH_SIZE": str(config.training.batch_size),
            "LEARNING_RATE": str(config.training.learning_rate),
        }

        # 添加其他配置项
        if hasattr(config, "fund_behavior"):
            env_config["FUND_BEHAVIOR"] = json.dumps(config.fund_behavior)

        # 添加股票池配置路径
        stock_pool_config_path = get_config_value(
            "stock_pool_config_path",
            "config/stock_pool_config.json",
        )
        env_config["STOCK_POOL_CONFIG_PATH"] = str(stock_pool_config_path)

        return env_config

    except CONFIG_UTILS_RECOVERABLE_EXCEPTIONS as e:
        # Fail-fast: env/config must not silently degrade in runtime code.
        logger.error("Failed to load env config from unified_config_v2: %s", e, exc_info=True)
        raise


def load_config(config_file: str = "config/config.json") -> JsonDict:
    """加载、验证并返回配置。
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
        logger.warning(
            "配置文件 '%s' 不存在。将尝试从统一配置系统创建默认配置。",
            config_file,
        )
        env_config = load_env()  # 使用新的 load_env 函数

        # 定义默认结构
        mongo_uri = env_config.get("TRAD_MONGO_URI", "mongodb://localhost:27017")
        mongo_host, mongo_port = _mongo_host_port_from_uri(str(mongo_uri))
        mongo_db_name = env_config.get("TRAD_MONGO_DB_NAME", "trading_system")
        redis_host = env_config.get("TRAD_REDIS_HOST", "localhost")
        redis_port = int(env_config.get("TRAD_REDIS_PORT", "6379"))
        redis_db = int(env_config.get("TRAD_REDIS_DB", "0"))

        default_config: JsonDict = {
            "global": {
                "data_path": env_config.get("DATA_CACHE_PATH", "data_cache/"),
                "log_level": env_config.get("LOG_LEVEL", "INFO"),
            },
            "api_keys": {
                "tushare": "",
            },
            "database": {
                "mongodb": {
                    "host": mongo_host,
                    "port": mongo_port,
                    "database": mongo_db_name,
                },
                "redis": {
                    "host": redis_host,
                    "port": redis_port,
                    "db": redis_db,
                },
            },
        }

        if not save_config(default_config, config_file):
            raise OSError(f"无法创建默认配置文件于 '{config_file}'")
        config = default_config
    else:
        try:
            with open(config_file, encoding="utf-8") as f:
                config = _dict_or_empty(json.load(f))
            logger.info("成功从 '%s' 加载配置。", config_file)
        except json.JSONDecodeError as e:
            logger.error("解析配置文件 '%s' 失败: %s", config_file, e)
            raise
        except OSError as e:
            logger.error("读取配置文件 '%s' 时发生未知错误: %s", config_file, e)
            raise

    # 验证配置
    validator: ConfigValidator = ConfigValidator()
    is_valid, errors = validator.validate_all_configs(config)
    if not is_valid:
        for error in errors:
            logger.error("配置错误: %s", error)
        logger.error("配置验证失败。请检查错误日志。")
        raise ValueError("配置无效。")

    logger.info("配置加载并验证成功。")
    return config


def save_config(config_data: Mapping[str, object], config_file: str = "config/config.json") -> bool:
    """将配置字典保存到JSON文件。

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
        logger.info("配置文件已成功保存至: %s", config_file)
        return True
    except (OSError, TypeError, ValueError) as e:
        logger.error("保存配置文件至 '%s' 失败: %s", config_file, e)
        return False
