"""Web性能配置管理

整合现有的多套性能配置，提供统一的配置接口。
"""

import json
import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

logger = logging.getLogger(__name__)

JsonDict = dict[str, object]


def _mapping_or_empty(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _bool_value(value: object, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized == "true":
            return True
        if normalized == "false":
            return False
    return default


def _int_value(value: object, default: int) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return default
    return default


def _float_value(value: object, default: float) -> float:
    if isinstance(value, bool):
        return default
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return default
    return default


def _str_value(value: object, default: str) -> str:
    return value if isinstance(value, str) else default


class OptimizationLevel(Enum):
    """优化级别"""

    DISABLED = "disabled"
    BASIC = "basic"
    STANDARD = "standard"
    AGGRESSIVE = "aggressive"
    MAXIMUM = "maximum"


def _optimization_level(value: object, default: OptimizationLevel) -> OptimizationLevel:
    if isinstance(value, OptimizationLevel):
        return value
    if isinstance(value, str):
        try:
            return OptimizationLevel(value.lower())
        except ValueError:
            return default
    return default


@dataclass
class RefreshConfig:
    """刷新配置"""

    enabled: bool = True
    min_interval: float = 1.0
    max_interval: float = 60.0
    auto_refresh: bool = True
    smart_refresh: bool = True
    batch_refresh: bool = True


@dataclass
class CacheConfig:
    """缓存配置"""

    enabled: bool = True
    memory_cache_size: int = 1000
    session_cache_enabled: bool = True
    persistent_cache_enabled: bool = False
    cache_ttl: int = 3600
    auto_cleanup: bool = True
    preload_enabled: bool = True


@dataclass
class OptimizationConfig:
    """优化配置"""

    level: OptimizationLevel = OptimizationLevel.STANDARD
    ui_optimization: bool = True
    data_optimization: bool = True
    memory_optimization: bool = True
    auto_optimization: bool = False
    optimization_interval: int = 300


@dataclass
class MonitoringConfig:
    """监控配置"""

    enabled: bool = True
    collect_interval: int = 30
    alert_enabled: bool = True
    export_enabled: bool = False
    retention_days: int = 7
    detailed_metrics: bool = False


@dataclass
class WebPerformanceConfig:
    """Web性能统一配置"""

    refresh: RefreshConfig = field(default_factory=RefreshConfig)
    cache: CacheConfig = field(default_factory=CacheConfig)
    optimization: OptimizationConfig = field(default_factory=OptimizationConfig)
    monitoring: MonitoringConfig = field(default_factory=MonitoringConfig)

    # 全局配置
    debug_mode: bool = False
    log_level: str = "INFO"
    performance_tracking: bool = True

    @classmethod
    def from_dict(cls, config_dict: Mapping[str, object]) -> "WebPerformanceConfig":
        """从字典创建配置"""
        refresh_data = _mapping_or_empty(config_dict.get("refresh"))
        cache_data = _mapping_or_empty(config_dict.get("cache"))
        optimization_data = _mapping_or_empty(config_dict.get("optimization"))
        monitoring_data = _mapping_or_empty(config_dict.get("monitoring"))

        refresh_config = RefreshConfig(
            enabled=_bool_value(refresh_data.get("enabled"), True),
            min_interval=_float_value(refresh_data.get("min_interval"), 1.0),
            max_interval=_float_value(refresh_data.get("max_interval"), 60.0),
            auto_refresh=_bool_value(refresh_data.get("auto_refresh"), True),
            smart_refresh=_bool_value(refresh_data.get("smart_refresh"), True),
            batch_refresh=_bool_value(refresh_data.get("batch_refresh"), True),
        )
        cache_config = CacheConfig(
            enabled=_bool_value(cache_data.get("enabled"), True),
            memory_cache_size=_int_value(cache_data.get("memory_cache_size"), 1000),
            session_cache_enabled=_bool_value(cache_data.get("session_cache_enabled"), True),
            persistent_cache_enabled=_bool_value(cache_data.get("persistent_cache_enabled"), False),
            cache_ttl=_int_value(cache_data.get("cache_ttl"), 3600),
            auto_cleanup=_bool_value(cache_data.get("auto_cleanup"), True),
            preload_enabled=_bool_value(cache_data.get("preload_enabled"), True),
        )
        optimization_config = OptimizationConfig(
            level=_optimization_level(
                optimization_data.get("level"),
                OptimizationLevel.STANDARD,
            ),
            ui_optimization=_bool_value(optimization_data.get("ui_optimization"), True),
            data_optimization=_bool_value(optimization_data.get("data_optimization"), True),
            memory_optimization=_bool_value(optimization_data.get("memory_optimization"), True),
            auto_optimization=_bool_value(optimization_data.get("auto_optimization"), False),
            optimization_interval=_int_value(
                optimization_data.get("optimization_interval"),
                300,
            ),
        )
        monitoring_config = MonitoringConfig(
            enabled=_bool_value(monitoring_data.get("enabled"), True),
            collect_interval=_int_value(monitoring_data.get("collect_interval"), 30),
            alert_enabled=_bool_value(monitoring_data.get("alert_enabled"), True),
            export_enabled=_bool_value(monitoring_data.get("export_enabled"), False),
            retention_days=_int_value(monitoring_data.get("retention_days"), 7),
            detailed_metrics=_bool_value(monitoring_data.get("detailed_metrics"), False),
        )

        return cls(
            refresh=refresh_config,
            cache=cache_config,
            optimization=optimization_config,
            monitoring=monitoring_config,
            debug_mode=_bool_value(config_dict.get("debug_mode"), False),
            log_level=_str_value(config_dict.get("log_level"), "INFO"),
            performance_tracking=_bool_value(config_dict.get("performance_tracking"), True),
        )

    def to_dict(self) -> JsonDict:
        """转换为字典"""
        return {
            "refresh": {
                "enabled": self.refresh.enabled,
                "min_interval": self.refresh.min_interval,
                "max_interval": self.refresh.max_interval,
                "auto_refresh": self.refresh.auto_refresh,
                "smart_refresh": self.refresh.smart_refresh,
                "batch_refresh": self.refresh.batch_refresh,
            },
            "cache": {
                "enabled": self.cache.enabled,
                "memory_cache_size": self.cache.memory_cache_size,
                "session_cache_enabled": self.cache.session_cache_enabled,
                "persistent_cache_enabled": self.cache.persistent_cache_enabled,
                "cache_ttl": self.cache.cache_ttl,
                "auto_cleanup": self.cache.auto_cleanup,
                "preload_enabled": self.cache.preload_enabled,
            },
            "optimization": {
                "level": self.optimization.level.value,
                "ui_optimization": self.optimization.ui_optimization,
                "data_optimization": self.optimization.data_optimization,
                "memory_optimization": self.optimization.memory_optimization,
                "auto_optimization": self.optimization.auto_optimization,
                "optimization_interval": self.optimization.optimization_interval,
            },
            "monitoring": {
                "enabled": self.monitoring.enabled,
                "collect_interval": self.monitoring.collect_interval,
                "alert_enabled": self.monitoring.alert_enabled,
                "export_enabled": self.monitoring.export_enabled,
                "retention_days": self.monitoring.retention_days,
                "detailed_metrics": self.monitoring.detailed_metrics,
            },
            "debug_mode": self.debug_mode,
            "log_level": self.log_level,
            "performance_tracking": self.performance_tracking,
        }

    @classmethod
    def load_from_file(cls, config_path: str) -> "WebPerformanceConfig":
        """从文件加载配置"""
        config_file = Path(config_path)
        if not config_file.exists():
            return cls()  # 返回默认配置

        try:
            with open(config_file, encoding="utf-8") as f:
                config_dict: object = json.load(f)
            if not isinstance(config_dict, Mapping):
                raise TypeError("config root must be an object")
            return cls.from_dict(config_dict)
        except (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError) as e:
            logger.error("加载配置文件失败: %s", e)
            return cls()  # 返回默认配置

    def save_to_file(self, config_path: str) -> bool:
        """保存配置到文件"""
        try:
            config_file = Path(config_path)
            config_file.parent.mkdir(parents=True, exist_ok=True)

            with open(config_file, "w", encoding="utf-8") as f:
                json.dump(self.to_dict(), f, indent=2, ensure_ascii=False)
            return True
        except (OSError, TypeError, ValueError, AttributeError) as e:
            logger.error("保存配置文件失败: %s", e)
            return False

    def update_from_env(self) -> None:
        """从环境变量更新配置"""
        # 刷新配置
        refresh_enabled = os.getenv("WEB_PERF_REFRESH_ENABLED")
        if refresh_enabled is not None:
            self.refresh.enabled = refresh_enabled.lower() == "true"
        if os.getenv("WEB_PERF_REFRESH_MIN_INTERVAL"):
            self.refresh.min_interval = float(os.getenv("WEB_PERF_REFRESH_MIN_INTERVAL", "0"))

        # 缓存配置
        cache_enabled = os.getenv("WEB_PERF_CACHE_ENABLED")
        if cache_enabled is not None:
            self.cache.enabled = cache_enabled.lower() == "true"
        if os.getenv("WEB_PERF_CACHE_SIZE"):
            self.cache.memory_cache_size = int(os.getenv("WEB_PERF_CACHE_SIZE", "0"))

        # 优化配置
        if os.getenv("WEB_PERF_OPTIMIZATION_LEVEL"):
            level_str = os.getenv("WEB_PERF_OPTIMIZATION_LEVEL", "").upper()
            try:
                self.optimization.level = OptimizationLevel(level_str.lower())
            except ValueError:
                pass

        # 监控配置
        monitoring_enabled = os.getenv("WEB_PERF_MONITORING_ENABLED")
        if monitoring_enabled is not None:
            self.monitoring.enabled = monitoring_enabled.lower() == "true"

        # 全局配置
        debug_mode = os.getenv("WEB_PERF_DEBUG_MODE")
        if debug_mode is not None:
            self.debug_mode = debug_mode.lower() == "true"
        log_level = os.getenv("WEB_PERF_LOG_LEVEL")
        if log_level is not None:
            self.log_level = log_level.upper()

    def validate(self) -> bool:
        """验证配置有效性"""
        try:
            # 验证刷新配置
            if self.refresh.min_interval <= 0 or self.refresh.max_interval <= 0:
                return False
            if self.refresh.min_interval > self.refresh.max_interval:
                return False

            # 验证缓存配置
            if self.cache.memory_cache_size <= 0:
                return False
            if self.cache.cache_ttl <= 0:
                return False

            # 验证监控配置
            if self.monitoring.collect_interval <= 0:
                return False
            if self.monitoring.retention_days <= 0:
                return False

            return True
        except (TypeError, ValueError, AttributeError):
            return False

    def get_effective_config(self) -> JsonDict:
        """获取生效的配置（考虑环境变量覆盖）"""
        # 先从环境变量更新
        self.update_from_env()
        return self.to_dict()


# 默认配置实例
DEFAULT_WEB_PERFORMANCE_CONFIG = WebPerformanceConfig()

# 配置文件路径
DEFAULT_CONFIG_PATH = "config/web_performance.json"
