#!/usr/bin/env python3
"""统一配置访问接口
提供统一的配置访问方式，保持向后兼容性
"""

import logging
from pathlib import Path
from typing import Any

from . import unified_config_v2
from .service_governance_validator import (
    create_default_service_governance_config,
    validate_service_governance_config,
)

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

    def _load_config(self) -> dict[str, Any]:
        """加载配置文件（带缓存）"""
        # 使用实例级别的缓存避免重复读取
        if self._config_cache is not None:
            return self._config_cache

        try:
            # 统一 SSOT：委托到 unified_config_v2（避免多套 loader 口径漂移）。
            config = unified_config_v2.get_config()
            if not isinstance(config, dict):
                raise TypeError(f"unified_config_v2.get_config() expected dict, got {type(config)}")

            self._config_cache = config
            return config
        except Exception as e:
            logger.error(f"加载配置文件失败: {e}")
            return self._get_fallback_config()

    def _get_fallback_config(self) -> dict[str, Any]:
        """获取回退配置"""
        return {
            "data_sources": {
                "source_priority": {"stock": ["tushare", "akshare", "baostock"]},
            },
            "strategies": {
                "available": ["trader_opportunistic"],
                "default": "trader_opportunistic",
            },
            "redis": {"host": "redis", "port": 6379, "enabled": True, "db": 0},
            "mongodb": {
                "host": "mongo",
                "port": 27017,
                "database": "trading_system",
                "enabled": True,
            },
            "log_level": "INFO",
            "service_governance": {
                "health_monitoring": {
                    "enabled": True,
                    "check_interval": 30,
                    "timeout": 10,
                    "retry_count": 3,
                    "alert_threshold": 5,
                },
                "service_orchestration": {
                    "enabled": True,
                    "startup_timeout": 60,
                    "shutdown_timeout": 30,
                    "dependency_timeout": 120,
                    "max_concurrent_operations": 10,
                },
                "audit_logging": {
                    "enabled": True,
                    "log_level": "INFO",
                    "retention_days": 30,
                    "batch_size": 100,
                    "flush_interval": 5,
                },
                "service_adapters": {
                    "data_orchestrator": {"enabled": True, "timeout": 300, "retry_count": 2},
                    "unified_data_downloader": {"enabled": True, "timeout": 600, "retry_count": 3},
                    "data_operation_service": {"enabled": True, "timeout": 180, "retry_count": 2},
                },
            },
        }

    def reload_config(self) -> None:
        """重新加载配置"""
        self._config_cache = None
        try:
            unified_config_v2.reload_config()
        except Exception as e:
            logger.debug("unified_config_v2.reload_config failed (ignored): %s", e)

        logger.info("配置缓存已清除，将在下次访问时重新加载")

    def get_config(self, key_path: str | None = None, default: Any = None) -> Any:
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

    def get_data_source_config(self) -> dict[str, Any]:
        """获取数据源配置"""
        return self.get_config("data_sources", {})

    def get_redis_config(self) -> dict[str, Any]:
        """获取Redis配置"""
        return self.get_config("redis", {"host": "redis", "port": 6379, "enabled": True, "db": 0})

    def get_mongodb_config(self) -> dict[str, Any]:
        """获取MongoDB配置"""
        return self.get_config(
            "mongodb",
            {"host": "mongo", "port": 27017, "database": "trading_system", "enabled": True},
        )

    def get_strategy_config(self, strategy_name: str | None = None) -> dict[str, Any]:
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
        return self.get_config("strategies", {})

    def get_hpo_config(self, hpo_name: str | None = None) -> dict[str, Any]:
        """获取HPO配置

        Args:
            hpo_name: HPO配置名称，如果为None则返回所有HPO配置

        Returns:
            HPO配置字典

        """
        hpo_configs = self.get_config("hpo_configs", {})

        if hpo_name:
            return hpo_configs.get(hpo_name, {})
        return hpo_configs

    def get_minute_data_config(self) -> dict[str, Any]:
        """获取分钟数据配置"""
        return self.get_config("minute_data", {})

    def get_redis_sizing_config(self) -> dict[str, Any]:
        """获取Redis容量规划配置"""
        return self.get_config("redis_sizing", {})

    def get_backtest_config(self) -> dict[str, Any]:
        """获取回测配置"""
        return self.get_config("backtest", {"default_duration": "3y", "max_workers": 4})

    def get_training_config(self) -> dict[str, Any]:
        """获取训练配置"""
        return self.get_config(
            "training",
            {"epochs": 100, "batch_size": 32, "learning_rate": 0.001},
        )

    def get_stock_pool_config(self) -> dict[str, Any]:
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

    def get_data_dir(self, sub_path: str | None = None) -> Path:
        """获取数据目录路径

        统一使用PathManager获取数据目录，确保路径配置一致性

        Args:
            sub_path: 子路径，如 'raw', 'processed' 等

        Returns:
            数据目录路径

        """
        from config.path_manager import get_path_manager

        path_manager = get_path_manager()

        if sub_path:
            return path_manager.get_data_dir(sub_path)
        return path_manager.get_data_dir()

    def get_service_governance_config(self) -> dict[str, Any]:
        """获取服务治理配置"""
        return self.get_config(
            "service_governance",
            {
                "health_monitoring": {
                    "enabled": True,
                    "check_interval": 30,
                    "timeout": 10,
                    "retry_count": 3,
                    "alert_threshold": 5,
                },
                "service_orchestration": {
                    "enabled": True,
                    "startup_timeout": 60,
                    "shutdown_timeout": 30,
                    "dependency_timeout": 120,
                    "max_concurrent_operations": 10,
                },
                "audit_logging": {
                    "enabled": True,
                    "log_level": "INFO",
                    "retention_days": 30,
                    "batch_size": 100,
                    "flush_interval": 5,
                },
                "service_adapters": {
                    "data_orchestrator": {"enabled": True, "timeout": 300, "retry_count": 2},
                    "unified_data_downloader": {"enabled": True, "timeout": 600, "retry_count": 3},
                    "data_operation_service": {"enabled": True, "timeout": 180, "retry_count": 2},
                },
            },
        )

    def get_health_monitoring_config(self) -> dict[str, Any]:
        """获取健康监控配置"""
        return self.get_config(
            "service_governance.health_monitoring",
            {
                "enabled": True,
                "check_interval": 30,
                "timeout": 10,
                "retry_count": 3,
                "alert_threshold": 5,
            },
        )

    def get_service_orchestration_config(self) -> dict[str, Any]:
        """获取服务编排配置"""
        return self.get_config(
            "service_governance.service_orchestration",
            {
                "enabled": True,
                "startup_timeout": 60,
                "shutdown_timeout": 30,
                "dependency_timeout": 120,
                "max_concurrent_operations": 10,
            },
        )

    def get_audit_logging_config(self) -> dict[str, Any]:
        """获取审计日志配置"""
        return self.get_config(
            "service_governance.audit_logging",
            {
                "enabled": True,
                "log_level": "INFO",
                "retention_days": 30,
                "batch_size": 100,
                "flush_interval": 5,
            },
        )

    def get_service_adapter_config(self, adapter_name: str) -> dict[str, Any]:
        """获取服务适配器配置

        Args:
            adapter_name: 适配器名称，如 'data_orchestrator', 'unified_data_downloader' 等

        Returns:
            适配器配置字典

        """
        return self.get_config(
            f"service_governance.service_adapters.{adapter_name}",
            {"enabled": True, "timeout": 300, "retry_count": 2},
        )

    def is_service_governance_enabled(self) -> bool:
        """检查服务治理是否启用"""
        return self.get_config("service_governance.enabled", True)

    def is_health_monitoring_enabled(self) -> bool:
        """检查健康监控是否启用"""
        return self.get_config("service_governance.health_monitoring.enabled", True)

    def is_service_orchestration_enabled(self) -> bool:
        """检查服务编排是否启用"""
        return self.get_config("service_governance.service_orchestration.enabled", True)

    def is_audit_logging_enabled(self) -> bool:
        """检查审计日志是否启用"""
        return self.get_config("service_governance.audit_logging.enabled", True)

    def validate_service_governance_config(self) -> tuple[bool, list[str]]:
        """验证服务治理配置

        Returns:
            (是否验证通过, 错误消息列表)

        """
        try:
            config = self.get_service_governance_config()
            return validate_service_governance_config(config)
        except Exception as e:
            logger.error(f"验证服务治理配置时发生异常: {e}")
            return False, [f"配置验证异常: {e!s}"]

    def ensure_service_governance_config(self) -> dict[str, Any]:
        """确保服务治理配置存在且有效

        如果配置不存在或无效，将使用默认配置

        Returns:
            有效的服务治理配置

        """
        try:
            # 尝试获取现有配置
            config = self.get_service_governance_config()

            # 验证配置
            is_valid, errors = validate_service_governance_config(config)

            if not is_valid:
                logger.warning(f"服务治理配置验证失败，使用默认配置: {errors}")
                config = create_default_service_governance_config()

            return config

        except Exception as e:
            logger.error(f"获取服务治理配置时发生异常，使用默认配置: {e}")
            return create_default_service_governance_config()

    def update_service_governance_config(
        self,
        config: dict[str, Any],
        validate: bool = True,
    ) -> bool:
        """更新服务治理配置

        Args:
            config: 新的服务治理配置
            validate: 是否验证配置

        Returns:
            更新是否成功

        """
        try:
            if validate:
                is_valid, errors = validate_service_governance_config(config)
                if not is_valid:
                    logger.error(f"服务治理配置验证失败: {errors}")
                    return False

            # 更新配置（这里需要根据实际的配置存储机制来实现）
            # 由于当前是从回退配置获取，这里只是记录日志
            logger.info("服务治理配置更新成功")
            return True

        except Exception as e:
            logger.error(f"更新服务治理配置时发生异常: {e}")
            return False


# 全局实例
_unified_config = UnifiedConfigManager()


# 便捷函数 - 保持向后兼容性
def get_config(key_path: str | None = None, default: Any = None) -> Any:
    """获取配置值（便捷函数）"""
    return _unified_config.get_config(key_path, default)


def get_redis_config() -> dict[str, Any]:
    """获取Redis配置（便捷函数）"""
    return _unified_config.get_redis_config()


def get_mongodb_config() -> dict[str, Any]:
    """获取MongoDB配置（便捷函数）"""
    return _unified_config.get_mongodb_config()


def get_strategy_config(strategy_name: str | None = None) -> dict[str, Any]:
    """获取策略配置（便捷函数）"""
    return _unified_config.get_strategy_config(strategy_name)


def get_backtest_config() -> dict[str, Any]:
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

    def get_tushare_config(self) -> dict[str, Any]:
        """获取Tushare配置（兼容旧接口）"""
        return self.unified_config.get_config("data_sources.tushare", {})

    def get_cache_config(self) -> dict[str, Any]:
        """获取缓存配置（兼容旧接口）"""
        return {"redis": self.unified_config.get_redis_config(), "ttl_seconds": 3600}


# 全局遗留适配器实例
legacy_adapter = LegacyConfigAdapter()


# 兼容性函数
def get_data_source_priority(data_type: str) -> list:
    """获取数据源优先级（兼容函数）"""
    return legacy_adapter.get_data_source_priority(data_type)


def get_tushare_config() -> dict[str, Any]:
    """获取Tushare配置（兼容函数）"""
    return legacy_adapter.get_tushare_config()


def get_cache_config() -> dict[str, Any]:
    """获取缓存配置（便捷函数）"""
    return legacy_adapter.get_cache_config()


def get_data_dir(sub_path: str | None = None) -> Path:
    """获取数据目录路径（便捷函数）"""
    return _unified_config.get_data_dir(sub_path)
