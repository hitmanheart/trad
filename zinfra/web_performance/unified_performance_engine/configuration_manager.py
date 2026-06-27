"""配置管理器 - 管理所有性能配置

负责集中管理所有性能相关的配置，支持动态配置更新和配置文件管理
核心功能:
- 配置集中管理：统一管理所有性能组件的配置
- 动态配置更新：支持运行时配置变更
- 配置验证：确保配置的有效性和一致性
- 配置持久化：支持配置的保存和加载

设计原则:
- 集中管理：所有配置通过统一接口管理
- 类型安全：强类型配置定义和验证
- 动态更新：支持运行时配置变更
- 向后兼容：配置变更保持向后兼容
"""

import json
import logging
import threading
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, TypeVar

# 向后兼容导入
from share.types.config_types import ConfigurationProfile

T = TypeVar("T")


@dataclass
class CacheConfig:
    """缓存配置"""

    # 内存缓存配置
    memory_cache_size: int = 1000
    memory_cache_ttl: int = 3600
    memory_cache_strategy: str = "lru"

    # 持久化缓存配置
    persistent_cache_enabled: bool = True
    persistent_cache_path: str = "./cache"
    persistent_cache_size: int = 10000
    persistent_cache_ttl: int = 86400

    # 缓存优化配置
    auto_optimization_enabled: bool = True
    optimization_interval: int = 300
    optimization_threshold: float = 0.8

    # 监控配置
    monitoring_enabled: bool = True
    monitoring_interval: int = 60


@dataclass
class OptimizationConfig:
    """优化配置"""

    # 优化策略配置
    default_optimization_level: str = "balanced"
    auto_optimization_enabled: bool = True
    optimization_interval: int = 600

    # UI优化配置
    ui_optimization_enabled: bool = True
    ui_lazy_loading: bool = True
    ui_component_caching: bool = True

    # 数据优化配置
    data_optimization_enabled: bool = True
    data_preloading: bool = True
    data_compression: bool = True

    # 系统优化配置
    memory_optimization_enabled: bool = True
    cpu_optimization_enabled: bool = True
    io_optimization_enabled: bool = True

    # 容器优化配置
    container_optimization_enabled: bool = True
    container_resource_limits: dict[str, Any] = field(default_factory=dict)


@dataclass
class RefreshConfig:
    """刷新配置"""

    # 全局刷新配置
    global_refresh_interval: float = 5.0
    auto_refresh_enabled: bool = True

    # 智能刷新配置
    smart_refresh_enabled: bool = True
    adaptive_interval: bool = True
    min_refresh_interval: float = 1.0
    max_refresh_interval: float = 30.0

    # 组件刷新配置
    component_refresh_enabled: bool = True
    batch_refresh_enabled: bool = True
    refresh_on_error: bool = True

    # 调度配置
    max_concurrent_refreshes: int = 3
    refresh_timeout: float = 30.0


@dataclass
class MonitoringConfig:
    """监控配置"""

    # 监控开关
    monitoring_enabled: bool = True
    collection_interval: float = 5.0
    retention_period: int = 3600

    # 告警配置
    alerting_enabled: bool = True
    alert_thresholds: dict[str, float] = field(default_factory=dict)
    alert_cooldown: float = 300.0

    # 指标配置
    metrics_enabled: list[str] = field(default_factory=list)
    custom_metrics_enabled: bool = True

    # 报告配置
    reporting_enabled: bool = True
    report_interval: int = 3600
    report_retention: int = 86400


@dataclass
class CoordinationConfig:
    """协调配置"""

    # 协调策略
    coordination_strategy: str = "adaptive"
    max_concurrent_tasks: int = 3
    task_timeout: float = 30.0

    # 冲突检测
    conflict_detection_enabled: bool = True
    conflict_resolution_enabled: bool = True

    # 资源管理
    resource_monitoring_enabled: bool = True
    resource_limits: dict[str, float] = field(default_factory=dict)

    # 优先级管理
    priority_scheduling_enabled: bool = True
    priority_weights: dict[str, float] = field(default_factory=dict)


@dataclass
class PerformanceConfig:
    """性能配置"""

    # 子配置
    cache: CacheConfig = field(default_factory=CacheConfig)
    optimization: OptimizationConfig = field(default_factory=OptimizationConfig)
    refresh: RefreshConfig = field(default_factory=RefreshConfig)
    monitoring: MonitoringConfig = field(default_factory=MonitoringConfig)
    coordination: CoordinationConfig = field(default_factory=CoordinationConfig)

    # 全局配置
    profile: ConfigurationProfile = ConfigurationProfile.DEVELOPMENT
    debug_enabled: bool = False
    logging_level: str = "INFO"

    # 元数据
    version: str = "1.0.0"
    created_at: datetime = field(default_factory=datetime.now)
    updated_at: datetime = field(default_factory=datetime.now)


class ConfigurationManager:
    """配置管理器"""

    def __init__(self, config_path: str | None = None) -> None:
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")

        # 配置文件路径
        self.config_path = Path(config_path) if config_path else Path("./config/performance.json")
        self.config_path.parent.mkdir(parents=True, exist_ok=True)

        # 当前配置
        self.current_config: PerformanceConfig = PerformanceConfig()
        self.config_lock = threading.RLock()

        # 配置变更回调
        self.change_callbacks: list[Callable[[PerformanceConfig], None]] = []
        self.callback_lock = threading.Lock()

        # 配置历史
        self.config_history: list[PerformanceConfig] = []
        self.max_history_size = 10

        # 配置验证器
        self.validators: dict[str, Callable[[Any], bool]] = {}

        # 初始化默认验证器
        self._initialize_validators()

        # 加载配置
        self.load_config()

        self.logger.info("配置管理器已初始化")

    def get_config(self) -> PerformanceConfig:
        """获取当前配置"""
        with self.config_lock:
            return self.current_config

    def update_config(self, config: PerformanceConfig, save: bool = True) -> bool:
        """更新配置"""
        try:
            # 验证配置
            if not self.validate_config(config):
                self.logger.error("配置验证失败")
                return False

            with self.config_lock:
                # 保存历史配置
                self.config_history.append(self.current_config)
                if len(self.config_history) > self.max_history_size:
                    self.config_history.pop(0)

                # 更新配置
                old_config = self.current_config
                self.current_config = config
                self.current_config.updated_at = datetime.now()

            # 保存到文件
            if save:
                self.save_config()

            # 通知配置变更
            self._notify_config_change(old_config, config)

            self.logger.info("配置已更新")
            return True

        except (OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("更新配置失败: %s", e)
            return False

    def update_cache_config(self, cache_config: CacheConfig, save: bool = True) -> bool:
        """更新缓存配置"""
        with self.config_lock:
            new_config = PerformanceConfig(
                cache=cache_config,
                optimization=self.current_config.optimization,
                refresh=self.current_config.refresh,
                monitoring=self.current_config.monitoring,
                coordination=self.current_config.coordination,
                profile=self.current_config.profile,
                debug_enabled=self.current_config.debug_enabled,
                logging_level=self.current_config.logging_level,
                version=self.current_config.version,
            )

        return self.update_config(new_config, save)

    def update_optimization_config(
        self,
        optimization_config: OptimizationConfig,
        save: bool = True,
    ) -> bool:
        """更新优化配置"""
        with self.config_lock:
            new_config = PerformanceConfig(
                cache=self.current_config.cache,
                optimization=optimization_config,
                refresh=self.current_config.refresh,
                monitoring=self.current_config.monitoring,
                coordination=self.current_config.coordination,
                profile=self.current_config.profile,
                debug_enabled=self.current_config.debug_enabled,
                logging_level=self.current_config.logging_level,
                version=self.current_config.version,
            )

        return self.update_config(new_config, save)

    def update_refresh_config(self, refresh_config: RefreshConfig, save: bool = True) -> bool:
        """更新刷新配置"""
        with self.config_lock:
            new_config = PerformanceConfig(
                cache=self.current_config.cache,
                optimization=self.current_config.optimization,
                refresh=refresh_config,
                monitoring=self.current_config.monitoring,
                coordination=self.current_config.coordination,
                profile=self.current_config.profile,
                debug_enabled=self.current_config.debug_enabled,
                logging_level=self.current_config.logging_level,
                version=self.current_config.version,
            )

        return self.update_config(new_config, save)

    def update_monitoring_config(
        self,
        monitoring_config: MonitoringConfig,
        save: bool = True,
    ) -> bool:
        """更新监控配置"""
        with self.config_lock:
            new_config = PerformanceConfig(
                cache=self.current_config.cache,
                optimization=self.current_config.optimization,
                refresh=self.current_config.refresh,
                monitoring=monitoring_config,
                coordination=self.current_config.coordination,
                profile=self.current_config.profile,
                debug_enabled=self.current_config.debug_enabled,
                logging_level=self.current_config.logging_level,
                version=self.current_config.version,
            )

        return self.update_config(new_config, save)

    def update_coordination_config(
        self,
        coordination_config: CoordinationConfig,
        save: bool = True,
    ) -> bool:
        """更新协调配置"""
        with self.config_lock:
            new_config = PerformanceConfig(
                cache=self.current_config.cache,
                optimization=self.current_config.optimization,
                refresh=self.current_config.refresh,
                monitoring=self.current_config.monitoring,
                coordination=coordination_config,
                profile=self.current_config.profile,
                debug_enabled=self.current_config.debug_enabled,
                logging_level=self.current_config.logging_level,
                version=self.current_config.version,
            )

        return self.update_config(new_config, save)

    def load_config(self) -> bool:
        """加载配置"""
        try:
            if not self.config_path.exists():
                self.logger.info("配置文件不存在，使用默认配置")
                self.save_config()  # 保存默认配置
                return True

            with open(self.config_path, encoding="utf-8") as f:
                config_data = json.load(f)

            # 转换为配置对象
            config = self._dict_to_config(config_data)

            with self.config_lock:
                self.current_config = config

            self.logger.info("配置已从文件加载: %s", self.config_path)
            return True

        except (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("加载配置失败: %s", e)
            return False

    def save_config(self) -> bool:
        """保存配置"""
        try:
            with self.config_lock:
                config_data = asdict(self.current_config)

            # 处理datetime序列化
            config_data = self._prepare_for_json(config_data)

            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(config_data, f, indent=2, ensure_ascii=False)

            self.logger.info("配置已保存到文件: %s", self.config_path)
            return True

        except (OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("保存配置失败: %s", e)
            return False

    def validate_config(self, config: PerformanceConfig) -> bool:
        """验证配置"""
        # 基本类型检查
        if not isinstance(config, PerformanceConfig):
            self.logger.error("配置类型错误")
            return False

        # 缓存配置验证
        if not self._validate_cache_config(config.cache):
            return False

        # 优化配置验证
        if not self._validate_optimization_config(config.optimization):
            return False

        # 刷新配置验证
        if not self._validate_refresh_config(config.refresh):
            return False

        # 监控配置验证
        if not self._validate_monitoring_config(config.monitoring):
            return False

        # 协调配置验证
        if not self._validate_coordination_config(config.coordination):
            return False

        return True

    def add_change_callback(self, callback: Callable[[PerformanceConfig], None]) -> None:
        """添加配置变更回调"""
        with self.callback_lock:
            self.change_callbacks.append(callback)

    def remove_change_callback(self, callback: Callable[[PerformanceConfig], None]) -> None:
        """移除配置变更回调"""
        with self.callback_lock:
            if callback in self.change_callbacks:
                self.change_callbacks.remove(callback)

    def get_config_history(self) -> list[PerformanceConfig]:
        """获取配置历史"""
        with self.config_lock:
            return self.config_history.copy()

    def rollback_config(self, steps: int = 1) -> bool:
        """回滚配置"""
        try:
            with self.config_lock:
                if len(self.config_history) < steps:
                    self.logger.error("配置历史不足，无法回滚%s步", steps)
                    return False

                # 获取回滚目标配置
                target_config = self.config_history[-steps]

                # 移除回滚的配置
                self.config_history = self.config_history[:-steps]

                # 应用回滚配置
                old_config = self.current_config
                self.current_config = target_config
                self.current_config.updated_at = datetime.now()

            # 保存配置
            self.save_config()

            # 通知配置变更
            self._notify_config_change(old_config, target_config)

            self.logger.info("配置已回滚%s步", steps)
            return True

        except (OSError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("配置回滚失败: %s", e)
            return False

    def reset_to_defaults(self) -> bool:
        """重置为默认配置"""
        default_config = PerformanceConfig()
        return self.update_config(default_config)

    def export_config(self, export_path: str) -> bool:
        """导出配置"""
        try:
            export_file = Path(export_path)
            export_file.parent.mkdir(parents=True, exist_ok=True)

            with self.config_lock:
                config_data = asdict(self.current_config)

            config_data = self._prepare_for_json(config_data)

            with open(export_file, "w", encoding="utf-8") as f:
                json.dump(config_data, f, indent=2, ensure_ascii=False)

            self.logger.info("配置已导出到: %s", export_path)
            return True

        except (OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("导出配置失败: %s", e)
            return False

    def import_config(self, import_path: str) -> bool:
        """导入配置"""
        try:
            import_file = Path(import_path)
            if not import_file.exists():
                self.logger.error("导入文件不存在 %s", import_path)
                return False

            with open(import_file, encoding="utf-8") as f:
                config_data = json.load(f)

            config = self._dict_to_config(config_data)

            return self.update_config(config)

        except (OSError, json.JSONDecodeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error("导入配置失败: %s", e)
            return False

    def _validate_cache_config(self, config: CacheConfig) -> bool:
        """验证缓存配置"""
        if config.memory_cache_size <= 0:
            self.logger.error("内存缓存大小必须大于0")
            return False

        if config.memory_cache_ttl <= 0:
            self.logger.error("内存缓存TTL必须大于0")
            return False

        if config.persistent_cache_size <= 0:
            self.logger.error("持久化缓存大小必须大于0")
            return False

        return True

    def _validate_optimization_config(self, config: OptimizationConfig) -> bool:
        """验证优化配置"""
        valid_levels = ["minimal", "balanced", "aggressive", "custom"]
        if config.default_optimization_level not in valid_levels:
            self.logger.error("无效的优化级别 %s", config.default_optimization_level)
            return False

        if config.optimization_interval <= 0:
            self.logger.error("优化间隔必须大于0")
            return False

        return True

    def _validate_refresh_config(self, config: RefreshConfig) -> bool:
        """验证刷新配置"""
        if config.global_refresh_interval <= 0:
            self.logger.error("全局刷新间隔必须大于0")
            return False

        if config.min_refresh_interval <= 0:
            self.logger.error("最小刷新间隔必须大于0")
            return False

        if config.max_refresh_interval <= config.min_refresh_interval:
            self.logger.error("最大刷新间隔必须大于最小刷新间隔")
            return False

        return True

    def _validate_monitoring_config(self, config: MonitoringConfig) -> bool:
        """验证监控配置"""
        if config.collection_interval <= 0:
            self.logger.error("收集间隔必须大于0")
            return False

        if config.retention_period <= 0:
            self.logger.error("保留期必须大于0")
            return False

        return True

    def _validate_coordination_config(self, config: CoordinationConfig) -> bool:
        """验证协调配置"""
        valid_strategies = ["sequential", "parallel", "priority", "resource", "adaptive"]
        if config.coordination_strategy not in valid_strategies:
            self.logger.error("无效的协调策略 %s", config.coordination_strategy)
            return False

        if config.max_concurrent_tasks <= 0:
            self.logger.error("最大并发任务数必须大于0")
            return False

        return True

    def _notify_config_change(self, old_config: PerformanceConfig, new_config: PerformanceConfig):
        """通知配置变更"""
        with self.callback_lock:
            for callback in self.change_callbacks:
                try:
                    callback(new_config)
                except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                    self.logger.error("配置变更回调执行失败: %s", e)

    def _dict_to_config(self, config_data: dict) -> PerformanceConfig:
        """字典转配置对象"""
        # 处理datetime字段
        if "created_at" in config_data:
            config_data["created_at"] = datetime.fromisoformat(config_data["created_at"])
        if "updated_at" in config_data:
            config_data["updated_at"] = datetime.fromisoformat(config_data["updated_at"])

        # 处理枚举字段
        if "profile" in config_data:
            config_data["profile"] = ConfigurationProfile(config_data["profile"])

        # 创建子配置对象
        if "cache" in config_data:
            config_data["cache"] = CacheConfig(**config_data["cache"])
        if "optimization" in config_data:
            config_data["optimization"] = OptimizationConfig(**config_data["optimization"])
        if "refresh" in config_data:
            config_data["refresh"] = RefreshConfig(**config_data["refresh"])
        if "monitoring" in config_data:
            config_data["monitoring"] = MonitoringConfig(**config_data["monitoring"])
        if "coordination" in config_data:
            config_data["coordination"] = CoordinationConfig(**config_data["coordination"])

        return PerformanceConfig(**config_data)

    def _prepare_for_json(self, data: object) -> object:
        """准备JSON序列化"""
        if isinstance(data, dict):
            return {k: self._prepare_for_json(v) for k, v in data.items()}
        if isinstance(data, list):
            return [self._prepare_for_json(item) for item in data]
        if isinstance(data, datetime):
            return data.isoformat()
        if isinstance(data, Enum):
            return data.value
        return data

    def _initialize_validators(self):
        """初始化验证器"""
        # 这里可以添加自定义验证器


class _ConfigurationManagerHolder:
    manager: ConfigurationManager | None = None


_CONFIGURATION_MANAGER_HOLDER = _ConfigurationManagerHolder()
_config_lock = threading.Lock()


def get_configuration_manager(config_path: str | None = None) -> ConfigurationManager:
    """获取配置管理器单例实例"""
    if _CONFIGURATION_MANAGER_HOLDER.manager is None:
        with _config_lock:
            if _CONFIGURATION_MANAGER_HOLDER.manager is None:
                _CONFIGURATION_MANAGER_HOLDER.manager = ConfigurationManager(config_path)

    return _CONFIGURATION_MANAGER_HOLDER.manager
