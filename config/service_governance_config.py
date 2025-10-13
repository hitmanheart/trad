#!/usr/bin/env python3
"""服务治理配置管理

提供服务治理相关的配置管理功能，包括：
1. 健康监控配置
2. 服务编排配置
3. 审计日志配置
4. 服务适配器配置
5. 默认配置和环境特定配置
"""

import os
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from config.unified_config import UnifiedConfigManager
from zservices.governance.health_monitor import HealthCheckStrategy


class ServiceGovernanceEnvironment(Enum):
    """服务治理环境类型"""

    DEVELOPMENT = "development"
    TESTING = "testing"
    STAGING = "staging"
    PRODUCTION = "production"


@dataclass
class HealthMonitoringConfig:
    """健康监控配置"""

    # 基础配置
    enabled: bool = True
    check_interval: int = 30  # 秒
    strategy: HealthCheckStrategy = HealthCheckStrategy.COMPREHENSIVE

    # 告警配置
    alert_threshold: int = 3  # 连续失败次数阈值
    enable_alerts: bool = True
    alert_channels: list[str] = field(default_factory=lambda: ["log"])

    # 自动恢复配置
    enable_auto_recovery: bool = True
    recovery_max_attempts: int = 3
    recovery_backoff_factor: float = 2.0
    recovery_initial_delay: int = 5  # 秒

    # 历史记录配置
    history_retention_days: int = 7
    max_history_entries_per_service: int = 1000

    # 性能配置
    max_concurrent_checks: int = 10
    check_timeout: int = 30  # 秒


@dataclass
class ServiceOrchestrationConfig:
    """服务编排配置"""

    # 基础配置
    enabled: bool = True
    max_concurrent_tasks: int = 10
    task_timeout: int = 300  # 秒

    # 依赖管理配置
    dependency_check_enabled: bool = True
    dependency_timeout: int = 60  # 秒
    circular_dependency_check: bool = True

    # 启动配置
    startup_retry_attempts: int = 3
    startup_retry_delay: int = 10  # 秒
    parallel_startup: bool = False

    # 关闭配置
    graceful_shutdown_timeout: int = 30  # 秒
    force_shutdown_after_timeout: bool = True

    # 任务队列配置
    task_queue_size: int = 100
    task_history_retention: int = 24  # 小时


@dataclass
class AuditLoggingConfig:
    """审计日志配置"""

    # 基础配置
    enabled: bool = True
    log_level: str = "INFO"

    # 日志格式配置
    include_timestamp: bool = True
    include_trace_id: bool = True
    include_service_context: bool = True

    # 存储配置
    log_to_file: bool = True
    log_file_path: str | None = None
    log_file_max_size: int = 100  # MB
    log_file_backup_count: int = 5

    # 数据库存储配置
    log_to_database: bool = False
    database_table: str = "service_audit_logs"

    # 过滤配置
    exclude_health_checks: bool = False
    exclude_config_access: bool = False
    sensitive_fields: list[str] = field(default_factory=lambda: ["password", "token", "secret"])

    # 性能配置
    async_logging: bool = True
    batch_size: int = 100
    flush_interval: int = 5  # 秒


@dataclass
class ServiceAdapterConfig:
    """服务适配器配置"""

    # 基础配置
    enabled: bool = True

    # 适配器特定配置
    unified_data_downloader: dict[str, Any] = field(default_factory=dict)
    data_operation_service: dict[str, Any] = field(default_factory=dict)

    # 通用适配器配置
    initialization_timeout: int = 60  # 秒
    health_check_timeout: int = 10  # 秒
    config_refresh_interval: int = 300  # 秒

    # 错误处理配置
    max_initialization_retries: int = 3
    initialization_retry_delay: int = 5  # 秒
    fallback_to_original_service: bool = True


@dataclass
class ServiceGovernanceConfig:
    """服务治理总配置"""

    # 环境配置
    environment: ServiceGovernanceEnvironment = ServiceGovernanceEnvironment.DEVELOPMENT

    # 子配置
    health_monitoring: HealthMonitoringConfig = field(default_factory=HealthMonitoringConfig)
    orchestration: ServiceOrchestrationConfig = field(default_factory=ServiceOrchestrationConfig)
    audit_logging: AuditLoggingConfig = field(default_factory=AuditLoggingConfig)
    service_adapters: ServiceAdapterConfig = field(default_factory=ServiceAdapterConfig)

    # 全局配置
    debug_mode: bool = False
    metrics_enabled: bool = True
    performance_monitoring: bool = True

    # 安全配置
    enable_service_authentication: bool = False
    service_auth_token_ttl: int = 3600  # 秒

    # 资源限制
    max_memory_usage_mb: int = 1024
    max_cpu_usage_percent: int = 80


class ServiceGovernanceConfigManager:
    """服务治理配置管理器"""

    def __init__(self, config_manager: UnifiedConfigManager = None):
        self.config_manager = config_manager or UnifiedConfigManager()
        self._config_cache: dict[str, ServiceGovernanceConfig] = {}
        self._environment = self._detect_environment()

    def _detect_environment(self) -> ServiceGovernanceEnvironment:
        """检测当前环境"""
        env_name = os.getenv("SERVICE_GOVERNANCE_ENV", "development").lower()

        try:
            return ServiceGovernanceEnvironment(env_name)
        except ValueError:
            return ServiceGovernanceEnvironment.DEVELOPMENT

    def get_config(
        self, environment: ServiceGovernanceEnvironment | None = None,
    ) -> ServiceGovernanceConfig:
        """获取服务治理配置"""
        env = environment or self._environment
        env_key = env.value

        if env_key in self._config_cache:
            return self._config_cache[env_key]

        # 加载基础配置
        base_config = self._load_base_config()

        # 加载环境特定配置
        env_config = self._load_environment_config(env)

        # 合并配置
        merged_config = self._merge_configs(base_config, env_config)

        # 缓存配置
        self._config_cache[env_key] = merged_config

        return merged_config

    def _load_base_config(self) -> ServiceGovernanceConfig:
        """加载基础配置"""
        try:
            config_data = self.config_manager.get_config("service_governance", {})
            return self._dict_to_config(config_data)
        except Exception:
            # 返回默认配置
            return ServiceGovernanceConfig()

    def _load_environment_config(self, environment: ServiceGovernanceEnvironment) -> dict[str, Any]:
        """加载环境特定配置"""
        try:
            env_section = f"service_governance_{environment.value}"
            return self.config_manager.get_config(env_section, {})
        except Exception:
            return {}

    def _dict_to_config(self, config_data: dict[str, Any]) -> ServiceGovernanceConfig:
        """将字典转换为配置对象"""
        config = ServiceGovernanceConfig()

        # 设置环境
        if "environment" in config_data:
            try:
                config.environment = ServiceGovernanceEnvironment(config_data["environment"])
            except ValueError:
                pass

        # 设置全局配置
        for field_name in [
            "debug_mode",
            "metrics_enabled",
            "performance_monitoring",
            "enable_service_authentication",
            "service_auth_token_ttl",
            "max_memory_usage_mb",
            "max_cpu_usage_percent",
        ]:
            if field_name in config_data:
                setattr(config, field_name, config_data[field_name])

        # 设置子配置
        if "health_monitoring" in config_data:
            config.health_monitoring = self._dict_to_health_config(config_data["health_monitoring"])

        if "orchestration" in config_data:
            config.orchestration = self._dict_to_orchestration_config(config_data["orchestration"])

        if "audit_logging" in config_data:
            config.audit_logging = self._dict_to_audit_config(config_data["audit_logging"])

        if "service_adapters" in config_data:
            config.service_adapters = self._dict_to_adapter_config(config_data["service_adapters"])

        return config

    def _dict_to_health_config(self, data: dict[str, Any]) -> HealthMonitoringConfig:
        """转换健康监控配置"""
        config = HealthMonitoringConfig()

        for field_name, value in data.items():
            if hasattr(config, field_name):
                if field_name == "strategy" and isinstance(value, str):
                    try:
                        setattr(config, field_name, HealthCheckStrategy(value))
                    except ValueError:
                        pass
                else:
                    setattr(config, field_name, value)

        return config

    def _dict_to_orchestration_config(self, data: dict[str, Any]) -> ServiceOrchestrationConfig:
        """转换服务编排配置"""
        config = ServiceOrchestrationConfig()

        for field_name, value in data.items():
            if hasattr(config, field_name):
                setattr(config, field_name, value)

        return config

    def _dict_to_audit_config(self, data: dict[str, Any]) -> AuditLoggingConfig:
        """转换审计日志配置"""
        config = AuditLoggingConfig()

        for field_name, value in data.items():
            if hasattr(config, field_name):
                setattr(config, field_name, value)

        return config

    def _dict_to_adapter_config(self, data: dict[str, Any]) -> ServiceAdapterConfig:
        """转换适配器配置"""
        config = ServiceAdapterConfig()

        for field_name, value in data.items():
            if hasattr(config, field_name):
                setattr(config, field_name, value)

        return config

    def _merge_configs(
        self, base_config: ServiceGovernanceConfig, env_overrides: dict[str, Any],
    ) -> ServiceGovernanceConfig:
        """合并基础配置和环境配置"""
        if not env_overrides:
            return base_config

        # 深度合并配置
        merged_data = self._config_to_dict(base_config)
        merged_data = self._deep_merge_dict(merged_data, env_overrides)

        return self._dict_to_config(merged_data)

    def _config_to_dict(self, config: ServiceGovernanceConfig) -> dict[str, Any]:
        """将配置对象转换为字典"""
        result = {
            "environment": config.environment.value,
            "debug_mode": config.debug_mode,
            "metrics_enabled": config.metrics_enabled,
            "performance_monitoring": config.performance_monitoring,
            "enable_service_authentication": config.enable_service_authentication,
            "service_auth_token_ttl": config.service_auth_token_ttl,
            "max_memory_usage_mb": config.max_memory_usage_mb,
            "max_cpu_usage_percent": config.max_cpu_usage_percent,
        }

        # 转换子配置
        result["health_monitoring"] = self._dataclass_to_dict(config.health_monitoring)
        result["orchestration"] = self._dataclass_to_dict(config.orchestration)
        result["audit_logging"] = self._dataclass_to_dict(config.audit_logging)
        result["service_adapters"] = self._dataclass_to_dict(config.service_adapters)

        return result

    def _dataclass_to_dict(self, obj) -> dict[str, Any]:
        """将数据类转换为字典"""
        result = {}

        for field_name in obj.__dataclass_fields__:
            value = getattr(obj, field_name)

            if isinstance(value, Enum):
                result[field_name] = value.value
            elif hasattr(value, "__dataclass_fields__"):
                result[field_name] = self._dataclass_to_dict(value)
            else:
                result[field_name] = value

        return result

    def _deep_merge_dict(self, base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
        """深度合并字典"""
        result = base.copy()

        for key, value in override.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = self._deep_merge_dict(result[key], value)
            else:
                result[key] = value

        return result

    def reload_config(self, environment: ServiceGovernanceEnvironment | None = None):
        """重新加载配置"""
        env = environment or self._environment
        env_key = env.value

        if env_key in self._config_cache:
            del self._config_cache[env_key]

    def get_environment_specific_config(self) -> dict[str, ServiceGovernanceConfig]:
        """获取所有环境的配置"""
        configs = {}

        for env in ServiceGovernanceEnvironment:
            configs[env.value] = self.get_config(env)

        return configs

    def validate_config(self, config: ServiceGovernanceConfig) -> list[str]:
        """验证配置有效性"""
        errors = []

        # 验证健康监控配置
        if config.health_monitoring.check_interval <= 0:
            errors.append("健康检查间隔必须大于0")

        if config.health_monitoring.alert_threshold <= 0:
            errors.append("告警阈值必须大于0")

        # 验证编排配置
        if config.orchestration.max_concurrent_tasks <= 0:
            errors.append("最大并发任务数必须大于0")

        if config.orchestration.task_timeout <= 0:
            errors.append("任务超时时间必须大于0")

        # 验证审计配置
        if config.audit_logging.log_to_file and not config.audit_logging.log_file_path:
            errors.append("启用文件日志时必须指定日志文件路径")

        # 验证资源限制
        if config.max_memory_usage_mb <= 0:
            errors.append("最大内存使用量必须大于0")

        if config.max_cpu_usage_percent <= 0 or config.max_cpu_usage_percent > 100:
            errors.append("CPU使用率限制必须在1-100之间")

        return errors


# 全局配置管理器实例
_global_config_manager: ServiceGovernanceConfigManager | None = None


def get_service_governance_config_manager() -> ServiceGovernanceConfigManager:
    """获取全局服务治理配置管理器"""
    global _global_config_manager

    if _global_config_manager is None:
        _global_config_manager = ServiceGovernanceConfigManager()

    return _global_config_manager


def get_service_governance_config(
    environment: ServiceGovernanceEnvironment | None = None,
) -> ServiceGovernanceConfig:
    """获取服务治理配置"""
    return get_service_governance_config_manager().get_config(environment)


# 环境特定的配置获取函数
def get_development_config() -> ServiceGovernanceConfig:
    """获取开发环境配置"""
    return get_service_governance_config(ServiceGovernanceEnvironment.DEVELOPMENT)


def get_testing_config() -> ServiceGovernanceConfig:
    """获取测试环境配置"""
    return get_service_governance_config(ServiceGovernanceEnvironment.TESTING)


def get_staging_config() -> ServiceGovernanceConfig:
    """获取预发布环境配置"""
    return get_service_governance_config(ServiceGovernanceEnvironment.STAGING)


def get_production_config() -> ServiceGovernanceConfig:
    """获取生产环境配置"""
    return get_service_governance_config(ServiceGovernanceEnvironment.PRODUCTION)
