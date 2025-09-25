#!/usr/bin/env python3
"""
统一配置访问接口
提供统一的配置访问方式，保持向后兼容性
"""

import json
import logging

from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


class UnifiedConfigManager:
    """统一配置管理器 - 提供统一的配置访问接口"""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if not hasattr(self, "_initialized"):
            self.config_dir = Path("config")
            self.main_config_path = self.config_dir / "config.json"
            self._config_cache = None
            self._initialized = True

    def _load_config(self) -> Dict[str, Any]:
        """加载配置文件（带缓存）"""
        # 使用实例级别的缓存避免内存泄漏
        if hasattr(self, "_config_cache"):
            return self._config_cache
        try:
            with open(self.main_config_path, encoding="utf-8") as f:
                config = json.load(f)
            logger.debug(f"配置已从 {self.main_config_path} 加载")
            # 缓存配置
            self._config_cache = config
            return config
        except Exception as e:
            logger.error(f"加载配置文件失败: {e}")
            return self._get_fallback_config()

    def _get_fallback_config(self) -> Dict[str, Any]:
        """获取回退配置"""
        return {
            "data_sources": {"source_priority": {"stock_daily": ["tushare", "akshare", "baostock"]}},
            "strategies": {"available": ["trader_opportunistic"], "default": "trader_opportunistic"},
            "redis": {"host": "redis", "port": 6379, "enabled": True, "db": 0},
            "mongodb": {"host": "mongo", "port": 27017, "database": "trading_system", "enabled": True},
            "log_level": "INFO",
        }

    def reload_config(self) -> None:
        """重新加载配置"""
        if hasattr(self, "_config_cache"):
            delattr(self, "_config_cache")
        logger.info("配置缓存已清除，将在下次访问时重新加载")

    def get_config(self, key_path: Optional[str] = None, default: Any = None) -> Any:
        """获取配置值

        Args:
            key_path: 配置键路径，如 'redis.host' 或 'strategies.default'
            default: 默认值

        Returns:
            配置值或默认值
        """
        config = self._load_config()

        if key_path is None:
            return config

        # 支持点分隔的键路径
        keys = key_path.split(".")
        value = config

        try:
            for key in keys:
                value = value[key]
            return value
        except (KeyError, TypeError):
            logger.debug(f"配置键 '{key_path}' 不存在，返回默认值: {default}")
            return default

    def get_data_source_config(self) -> Dict[str, Any]:
        """获取数据源配置"""
        return self.get_config("data_sources", {})

    def get_redis_config(self) -> Dict[str, Any]:
        """获取Redis配置"""
        return self.get_config("redis", {"host": "redis", "port": 6379, "enabled": True, "db": 0})

    def get_mongodb_config(self) -> Dict[str, Any]:
        """获取MongoDB配置"""
        return self.get_config(
            "mongodb", {"host": "mongo", "port": 27017, "database": "trading_system", "enabled": True}
        )

    def get_strategy_config(self, strategy_name: Optional[str] = None) -> Dict[str, Any]:
        """获取策略配置

        Args:
            strategy_name: 策略名称，如果为None则返回所有策略配置

        Returns:
            策略配置字典
        """
        if strategy_name:
            # 先从strategy_configs中查找
            strategy_configs = self.get_config("strategy_configs", {})
            if strategy_name in strategy_configs:
                return strategy_configs[strategy_name]

            # 回退到strategies配置
            strategies = self.get_config("strategies", {})
            return strategies.get(strategy_name, {})
        else:
            return self.get_config("strategies", {})

    def get_hpo_config(self, hpo_name: Optional[str] = None) -> Dict[str, Any]:
        """获取HPO配置

        Args:
            hpo_name: HPO配置名称，如果为None则返回所有HPO配置

        Returns:
            HPO配置字典
        """
        hpo_configs = self.get_config("hpo_configs", {})

        if hpo_name:
            return hpo_configs.get(hpo_name, {})
        else:
            return hpo_configs

    def get_minute_data_config(self) -> Dict[str, Any]:
        """获取分钟数据配置"""
        return self.get_config("minute_data", {})

    def get_redis_sizing_config(self) -> Dict[str, Any]:
        """获取Redis容量规划配置"""
        return self.get_config("redis_sizing", {})

    def get_backtest_config(self) -> Dict[str, Any]:
        """获取回测配置"""
        return self.get_config("backtest", {"default_duration": "3y", "max_workers": 4})

    def get_training_config(self) -> Dict[str, Any]:
        """获取训练配置"""
        return self.get_config("training", {"epochs": 100, "batch_size": 32, "learning_rate": 0.001})

    def get_stock_pool_config(self) -> Dict[str, Any]:
        """获取股票池配置"""
        return self.get_config("stock_pool", {})

    def get_log_level(self) -> str:
        """获取日志级别"""
        return self.get_config("log_level", "INFO")

    def is_redis_enabled(self) -> bool:
        """检查Redis是否启用"""
        return self.get_config("redis.enabled", True)

    def is_mongodb_enabled(self) -> bool:
        """检查MongoDB是否启用"""
        return self.get_config("mongodb.enabled", True)

    def get_default_strategy(self) -> str:
        """获取默认策略"""
        return self.get_config("strategies.default", "trader_opportunistic")

    def get_available_strategies(self) -> list:
        """获取可用策略列表"""
        return self.get_config("strategies.available", [])


# 全局实例
_unified_config = UnifiedConfigManager()


# 便捷函数 - 保持向后兼容性
def get_config(key_path: Optional[str] = None, default: Any = None) -> Any:
    """获取配置值（便捷函数）"""
    return _unified_config.get_config(key_path, default)


def get_redis_config() -> Dict[str, Any]:
    """获取Redis配置（便捷函数）"""
    return _unified_config.get_redis_config()


def get_mongodb_config() -> Dict[str, Any]:
    """获取MongoDB配置（便捷函数）"""
    return _unified_config.get_mongodb_config()


def get_strategy_config(strategy_name: Optional[str] = None) -> Dict[str, Any]:
    """获取策略配置（便捷函数）"""
    return _unified_config.get_strategy_config(strategy_name)


def get_backtest_config() -> Dict[str, Any]:
    """获取回测配置（便捷函数）"""
    return _unified_config.get_backtest_config()


def reload_config() -> None:
    """重新加载配置（便捷函数）"""
    _unified_config.reload_config()


# 向后兼容性支持
class LegacyConfigAdapter:
    """遗留配置适配器 - 保持与旧代码的兼容性"""

    def __init__(self):
        self.unified_config = _unified_config

    def get_data_source_priority(self, data_type: str) -> list:
        """获取数据源优先级（兼容旧接口）"""
        source_priority = self.unified_config.get_config("data_sources.source_priority", {})
        return source_priority.get(data_type, [])

    def get_tushare_config(self) -> Dict[str, Any]:
        """获取Tushare配置（兼容旧接口）"""
        return self.unified_config.get_config("data_sources.tushare", {})

    def get_cache_config(self) -> Dict[str, Any]:
        """获取缓存配置（兼容旧接口）"""
        return {"redis": self.unified_config.get_redis_config(), "ttl_seconds": 3600}


# 全局遗留适配器实例
legacy_adapter = LegacyConfigAdapter()


# 兼容性函数
def get_data_source_priority(data_type: str) -> list:
    """获取数据源优先级（兼容函数）"""
    return legacy_adapter.get_data_source_priority(data_type)


def get_tushare_config() -> Dict[str, Any]:
    """获取Tushare配置（兼容函数）"""
    return legacy_adapter.get_tushare_config()


def get_cache_config() -> Dict[str, Any]:
    """获取缓存配置（兼容函数）"""
    return legacy_adapter.get_cache_config()
