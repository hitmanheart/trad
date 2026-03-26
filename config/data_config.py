"""数据配置模块

提供数据相关的配置管理功能，包括数据路径、存储配置等。
"""

import os
import tempfile
from pathlib import Path
from typing import Any

from config.path_manager import get_path_manager
from config.unified_config_v2 import config_manager as unified_config_manager
from zinfra.config.path_settings import DEFAULT_DATA_DIR, resolve_data_dir
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)

# 默认数据配置
DEFAULT_DATA_CONFIG = {
    # 数据根目录配置
    "data_root": "/app/trad_data/unified/raw",
    "stock_data_root": "/app/trad_data/unified/raw/stock",
    "fund_data_root": "/app/trad_data/unified/raw/fund",
    "index_data_root": "/app/trad_data/unified/raw/index",
    "news_data_root": "/app/trad_data/unified/raw/news",
    "technical_data_root": "/app/trad_data/unified/raw/stock/technical",
    "fundamental_data_root": "/app/trad_data/unified/raw/stock/fundamental",
    "minute_data_root": "/app/trad_data/unified/raw/stock/minute",
    # 元数据存储配置
    # B2：legacy trad_data/metadata/** 已退役；统一使用 unified metadata SSOT
    "metadata_root": "/app/trad_data/unified/metadata",
    "metadata_storage_root": "/app/trad_data/unified/metadata/storage",
    # 缓存配置
    "cache_root": "/app/cache",
    "cache_enabled": True,
    "cache_ttl": 3600,  # 缓存过期时间（秒）
    # 数据质量配置
    "quality_check_enabled": True,
    "quality_score_threshold": 0.8,
    "max_missing_days": 5,
    # 数据下载配置
    "download_batch_size": 100,
    "download_timeout": 300,
    "max_retry_attempts": 3,
    "retry_delay": 5,
    # 数据处理配置
    "parallel_processing": True,
    "max_workers": 4,
    "chunk_size": 1000,
    # 存储配置
    "file_format": "csv",
    "compression": None,  # 'gzip', 'bz2', 'xz' 或 None
    "encoding": "utf-8",
    # 数据类型特定配置
    "data_types": {
        "stock": {
            "expected_trading_days_per_year": 250,
            "min_symbols_threshold": 100,
            "quality_check_enabled": True,
            "real_time_update_supported": True,
            "file_patterns": ["*.csv", "*daily*.csv"],
            "date_columns": ["date", "Date", "DATE", "trade_date"],
            "key_columns": ["open", "high", "low", "close", "volume"],
        },
        "fund_data": {
            "expected_trading_days_per_year": 250,
            "min_symbols_threshold": 50,
            "quality_check_enabled": True,
            "real_time_update_supported": False,
            "file_patterns": ["*.csv", "*nav*.csv"],
            "date_columns": ["date", "Date", "DATE", "nav_date"],
            "key_columns": ["nav", "accumulated_nav", "daily_return"],
        },
        "index": {
            "expected_trading_days_per_year": 250,
            "min_symbols_threshold": 20,
            "quality_check_enabled": True,
            "real_time_update_supported": True,
            "file_patterns": ["*.csv", "*index*.csv"],
            "date_columns": ["date", "Date", "DATE", "trade_date"],
            "key_columns": ["open", "high", "low", "close", "volume"],
        },
    },
    # 环境特定配置
    "environment": {
        "development": {"debug_mode": True, "log_level": "DEBUG", "cache_enabled": False},
        "testing": {
            "debug_mode": True,
            "log_level": "DEBUG",
            "cache_enabled": False,
            # lazy-created in _load_config() to avoid import-time side effects
            "data_root": None,
            "metadata_root": None,
        },
        "production": {"debug_mode": False, "log_level": "INFO", "cache_enabled": True},
    },
}


class DataConfigManager:
    """数据配置管理器"""

    def __init__(self):
        self._config = None
        self._config_manager = None

    def _get_config_manager(self):
        """获取配置管理器实例"""
        if self._config_manager is None:
            try:
                self._config_manager = unified_config_manager
            except Exception:
                # 如果无法获取ConfigManager，使用默认配置
                self._config_manager = None
        return self._config_manager

    def _load_config(self) -> dict[str, Any]:
        """加载数据配置"""
        if self._config is not None:
            return self._config

        # 从环境变量获取当前环境
        current_env = os.getenv("ENVIRONMENT", "development")

        # 基础配置
        config = DEFAULT_DATA_CONFIG.copy()

        # 应用环境特定配置
        env_map = config.get("environment")
        if isinstance(env_map, dict) and current_env in env_map:
            env_config = env_map[current_env]
            if isinstance(env_config, dict):
                config.update(env_config)

        if current_env == "testing":
            if config.get("data_root") is None:
                config["data_root"] = tempfile.mkdtemp(prefix="test_data_")
            if config.get("metadata_root") is None:
                config["metadata_root"] = tempfile.mkdtemp(prefix="test_metadata_")

        # 尝试从配置管理器获取额外配置
        config_manager = self._get_config_manager()
        if config_manager:
            try:
                # 获取数据相关配置
                data_config = config_manager.get_config("data", {})
                if data_config:
                    config.update(data_config)

                # 获取路径配置
                path_config = config_manager.get_config("paths", {})
                if path_config:
                    # 更新数据路径配置
                    for key, value in path_config.items():
                        if key.endswith("_root") or key.endswith("_dir"):
                            config[key] = value
            except Exception as e:
                logger.warning("Failed to load config from ConfigManager: %s", e)

        # 基于路径 SSOT 补齐默认路径（避免散落默认值与 data/ 复活）
        # testing 环境保持原有临时目录策略，避免污染真实数据目录
        if current_env != "testing":
            trad_data_root = resolve_data_dir(default=DEFAULT_DATA_DIR).rstrip("/")
            derived_defaults = {
                "data_root": f"{trad_data_root}/unified/raw",
                "stock_data_root": f"{trad_data_root}/unified/raw/stock",
                "fund_data_root": f"{trad_data_root}/unified/raw/fund",
                "index_data_root": f"{trad_data_root}/unified/raw/index",
                "news_data_root": f"{trad_data_root}/unified/raw/news",
                "technical_data_root": f"{trad_data_root}/unified/raw/stock/technical",
                "fundamental_data_root": f"{trad_data_root}/unified/raw/stock/fundamental",
                "minute_data_root": f"{trad_data_root}/unified/raw/stock/minute",
                "metadata_root": f"{trad_data_root}/unified/metadata",
                "metadata_storage_root": f"{trad_data_root}/unified/metadata/storage",
            }
            for key, value in derived_defaults.items():
                current_value = config.get(key)
                if current_value is None or str(current_value).startswith("/app/trad_data"):
                    config[key] = value

        # 从环境变量覆盖配置（非路径项）
        self._apply_env_overrides(config)

        self._config = config
        return config

    def _apply_env_overrides(self, config: dict[str, Any]) -> None:
        """应用环境变量覆盖"""
        env_mappings = {
            "CACHE_ENABLED": "cache_enabled",
            "QUALITY_CHECK_ENABLED": "quality_check_enabled",
            "MAX_WORKERS": "max_workers",
        }

        for env_key, config_key in env_mappings.items():
            env_value = os.getenv(env_key)
            if env_value is not None:
                # 处理布尔值
                if config_key in ["cache_enabled", "quality_check_enabled"]:
                    config[config_key] = env_value.lower() in ("true", "1", "yes", "on")
                # 处理整数值
                elif config_key in ["max_workers", "cache_ttl", "download_timeout"]:
                    try:
                        config[config_key] = int(env_value)
                    except ValueError:
                        pass
                # 处理字符串值
                else:
                    config[config_key] = env_value

    def ensure_paths_exist(self, config: dict[str, Any] | None = None) -> None:
        """显式确保配置的路径存在（避免加载期副作用）。"""
        if config is None:
            config = self._load_config()
        path_keys = ["metadata_root", "metadata_storage_root", "cache_root"]

        for key in path_keys:
            if key in config:
                path = Path(config[key])
                try:
                    path.mkdir(parents=True, exist_ok=True)
                except Exception as e:
                    logger.warning("Failed to create directory %s: %s", path, e)

    def get_config(self) -> dict[str, Any]:
        """获取完整的数据配置"""
        return self._load_config()

    def get(self, key: str, default: Any = None) -> Any:
        """获取特定配置项"""
        config = self._load_config()
        return config.get(key, default)

    def get_data_type_config(self, data_type: str) -> dict[str, Any]:
        """获取特定数据类型的配置"""
        config = self._load_config()
        return config.get("data_types", {}).get(data_type, {})

    def get_data_root(self, data_type: str | None = None) -> str:
        """获取数据根目录"""
        config = self._load_config()

        if data_type:
            key = f"{data_type}_data_root"
            return config.get(key, config.get("data_root", "/app/trad_data/unified/raw"))

        return config.get("data_root", "/app/trad_data/unified/raw")

    def get_metadata_root(self) -> str:
        """获取元数据根目录（委托 PathManager，失败兜底旧值）"""
        config = self._load_config()
        try:
            return str(get_path_manager().get_metadata_dir())
        except Exception:
            return config.get("metadata_root", "/app/trad_data/unified/metadata")

    def is_cache_enabled(self) -> bool:
        """检查缓存是否启用"""
        config = self._load_config()
        return config.get("cache_enabled", True)

    def is_quality_check_enabled(self) -> bool:
        """检查质量检查是否启用"""
        config = self._load_config()
        return config.get("quality_check_enabled", True)

    def reload(self) -> None:
        """重新加载配置"""
        self._config = None
        self._config_manager = None


# 全局数据配置管理器实例
_data_config_manager = DataConfigManager()


def get_data_config() -> dict[str, Any]:
    """获取数据配置

    Returns:
        Dict[str, Any]: 数据配置字典

    """
    return _data_config_manager.get_config()


def get_data_config_item(key: str, default: Any = None) -> Any:
    """获取特定的数据配置项

    Args:
        key: 配置键
        default: 默认值

    Returns:
        Any: 配置值

    """
    return _data_config_manager.get(key, default)


def get_data_type_config(data_type: str) -> dict[str, Any]:
    """获取特定数据类型的配置

    Args:
        data_type: 数据类型（如 'stock', 'fund', 'index'）

    Returns:
        Dict[str, Any]: 数据类型配置

    """
    return _data_config_manager.get_data_type_config(data_type)


def get_data_root(data_type: str | None = None) -> str:
    """获取数据根目录

    Args:
        data_type: 数据类型，如果指定则返回该类型的专用目录

    Returns:
        str: 数据根目录路径

    """
    return _data_config_manager.get_data_root(data_type)


def get_metadata_root() -> str:
    """获取元数据根目录

    Returns:
        str: 元数据根目录路径

    """
    return _data_config_manager.get_metadata_root()


def is_cache_enabled() -> bool:
    """检查缓存是否启用

    Returns:
        bool: 缓存是否启用

    """
    return _data_config_manager.is_cache_enabled()


def is_quality_check_enabled() -> bool:
    """检查质量检查是否启用

    Returns:
        bool: 质量检查是否启用

    """
    return _data_config_manager.is_quality_check_enabled()


def reload_data_config() -> None:
    """重新加载数据配置"""
    _data_config_manager.reload()


def ensure_data_paths_exist() -> None:
    """显式创建数据相关目录（避免加载期副作用）。"""
    _data_config_manager.ensure_paths_exist()
