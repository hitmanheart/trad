#!/usr/bin/env python3
"""服务治理配置验证器

设计原则：
1. 配置验证：确保服务治理配置的有效性和完整性
2. 类型安全：提供强类型的配置验证
3. 错误处理：提供详细的配置错误信息
4. 扩展性：支持新的配置项验证
5. 向后兼容：保持配置格式的向后兼容性
"""

import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class ValidationError:
    """配置验证错误"""

    field: str
    message: str
    value: Any = None

    def __str__(self) -> str:
        if self.value is not None:
            return f"配置字段 '{self.field}' 验证失败: {self.message} (当前值: {self.value})"
        return f"配置字段 '{self.field}' 验证失败: {self.message}"


class ServiceGovernanceConfigValidator:
    """服务治理配置验证器"""

    def __init__(self):
        self.errors: list[ValidationError] = []

    def validate(self, config: dict[str, Any]) -> bool:
        """验证服务治理配置

        Args:
            config: 服务治理配置字典

        Returns:
            验证是否通过

        """
        self.errors.clear()

        try:
            # 验证健康监控配置
            if "health_monitoring" in config:
                self._validate_health_monitoring(config["health_monitoring"])

            # 验证服务编排配置
            if "service_orchestration" in config:
                self._validate_service_orchestration(config["service_orchestration"])

            # 验证审计日志配置
            if "audit_logging" in config:
                self._validate_audit_logging(config["audit_logging"])

            # 验证服务适配器配置
            if "service_adapters" in config:
                self._validate_service_adapters(config["service_adapters"])

            return len(self.errors) == 0

        except Exception as e:
            logger.error(f"配置验证过程中发生异常: {e}")
            self.errors.append(ValidationError("general", f"验证过程异常: {e!s}"))
            return False

    def get_errors(self) -> list[ValidationError]:
        """获取验证错误列表"""
        return self.errors.copy()

    def get_error_messages(self) -> list[str]:
        """获取错误消息列表"""
        return [str(error) for error in self.errors]

    def _validate_health_monitoring(self, config: dict[str, Any]) -> None:
        """验证健康监控配置"""
        # 验证启用状态
        if "enabled" in config:
            if not isinstance(config["enabled"], bool):
                self.errors.append(
                    ValidationError("health_monitoring.enabled", "必须是布尔值", config["enabled"]),
                )

        # 验证检查间隔
        if "check_interval" in config:
            interval = config["check_interval"]
            if not isinstance(interval, int | float) or interval <= 0:
                self.errors.append(
                    ValidationError("health_monitoring.check_interval", "必须是正数", interval),
                )

        # 验证超时时间
        if "timeout" in config:
            timeout = config["timeout"]
            if not isinstance(timeout, int | float) or timeout <= 0:
                self.errors.append(
                    ValidationError("health_monitoring.timeout", "必须是正数", timeout),
                )

        # 验证重试次数
        if "retry_count" in config:
            retry_count = config["retry_count"]
            if not isinstance(retry_count, int) or retry_count < 0:
                self.errors.append(
                    ValidationError("health_monitoring.retry_count", "必须是非负整数", retry_count),
                )

        # 验证告警阈值
        if "alert_threshold" in config:
            threshold = config["alert_threshold"]
            if not isinstance(threshold, int) or threshold <= 0:
                self.errors.append(
                    ValidationError("health_monitoring.alert_threshold", "必须是正整数", threshold),
                )

    def _validate_service_orchestration(self, config: dict[str, Any]) -> None:
        """验证服务编排配置"""
        # 验证启用状态
        if "enabled" in config:
            if not isinstance(config["enabled"], bool):
                self.errors.append(
                    ValidationError(
                        "service_orchestration.enabled",
                        "必须是布尔值",
                        config["enabled"],
                    ),
                )

        # 验证启动超时
        if "startup_timeout" in config:
            timeout = config["startup_timeout"]
            if not isinstance(timeout, int | float) or timeout <= 0:
                self.errors.append(
                    ValidationError("service_orchestration.startup_timeout", "必须是正数", timeout),
                )

        # 验证关闭超时
        if "shutdown_timeout" in config:
            timeout = config["shutdown_timeout"]
            if not isinstance(timeout, int | float) or timeout <= 0:
                self.errors.append(
                    ValidationError(
                        "service_orchestration.shutdown_timeout", "必须是正数", timeout
                    ),
                )

        # 验证依赖超时
        if "dependency_timeout" in config:
            timeout = config["dependency_timeout"]
            if not isinstance(timeout, int | float) or timeout <= 0:
                self.errors.append(
                    ValidationError(
                        "service_orchestration.dependency_timeout",
                        "必须是正数",
                        timeout,
                    ),
                )

        # 验证最大并发操作数
        if "max_concurrent_operations" in config:
            max_ops = config["max_concurrent_operations"]
            if not isinstance(max_ops, int) or max_ops <= 0:
                self.errors.append(
                    ValidationError(
                        "service_orchestration.max_concurrent_operations",
                        "必须是正整数",
                        max_ops,
                    ),
                )

    def _validate_audit_logging(self, config: dict[str, Any]) -> None:
        """验证审计日志配置"""
        # 验证启用状态
        if "enabled" in config:
            if not isinstance(config["enabled"], bool):
                self.errors.append(
                    ValidationError("audit_logging.enabled", "必须是布尔值", config["enabled"]),
                )

        # 验证日志级别
        if "log_level" in config:
            log_level = config["log_level"]
            valid_levels = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
            if not isinstance(log_level, str) or log_level.upper() not in valid_levels:
                self.errors.append(
                    ValidationError(
                        "audit_logging.log_level",
                        f"必须是有效的日志级别: {', '.join(valid_levels)}",
                        log_level,
                    ),
                )

        # 验证保留天数
        if "retention_days" in config:
            days = config["retention_days"]
            if not isinstance(days, int) or days <= 0:
                self.errors.append(
                    ValidationError("audit_logging.retention_days", "必须是正整数", days),
                )

        # 验证批处理大小
        if "batch_size" in config:
            batch_size = config["batch_size"]
            if not isinstance(batch_size, int) or batch_size <= 0:
                self.errors.append(
                    ValidationError("audit_logging.batch_size", "必须是正整数", batch_size),
                )

        # 验证刷新间隔
        if "flush_interval" in config:
            interval = config["flush_interval"]
            if not isinstance(interval, int | float) or interval <= 0:
                self.errors.append(
                    ValidationError("audit_logging.flush_interval", "必须是正数", interval),
                )

    def _validate_service_adapters(self, config: dict[str, Any]) -> None:
        """验证服务适配器配置"""
        known_adapters = ["data_orchestrator", "unified_data_downloader", "data_operation_service"]

        for adapter_name, adapter_config in config.items():
            if not isinstance(adapter_config, dict):
                self.errors.append(
                    ValidationError(
                        f"service_adapters.{adapter_name}",
                        "适配器配置必须是字典",
                        adapter_config,
                    ),
                )
                continue

            # 验证启用状态
            if "enabled" in adapter_config:
                if not isinstance(adapter_config["enabled"], bool):
                    self.errors.append(
                        ValidationError(
                            f"service_adapters.{adapter_name}.enabled",
                            "必须是布尔值",
                            adapter_config["enabled"],
                        ),
                    )

            # 验证超时时间
            if "timeout" in adapter_config:
                timeout = adapter_config["timeout"]
                if not isinstance(timeout, int | float) or timeout <= 0:
                    self.errors.append(
                        ValidationError(
                            f"service_adapters.{adapter_name}.timeout",
                            "必须是正数",
                            timeout,
                        ),
                    )

            # 验证重试次数
            if "retry_count" in adapter_config:
                retry_count = adapter_config["retry_count"]
                if not isinstance(retry_count, int) or retry_count < 0:
                    self.errors.append(
                        ValidationError(
                            f"service_adapters.{adapter_name}.retry_count",
                            "必须是非负整数",
                            retry_count,
                        ),
                    )

            # 警告未知的适配器
            if adapter_name not in known_adapters:
                logger.warning(f"未知的服务适配器: {adapter_name}")


def validate_service_governance_config(config: dict[str, Any]) -> tuple[bool, list[str]]:
    """验证服务治理配置的便捷函数

    Args:
        config: 服务治理配置字典

    Returns:
        (是否验证通过, 错误消息列表)

    """
    validator = ServiceGovernanceConfigValidator()
    is_valid = validator.validate(config)
    errors = validator.get_error_messages()

    return is_valid, errors


def create_default_service_governance_config() -> dict[str, Any]:
    """创建默认的服务治理配置

    Returns:
        默认配置字典

    """
    return {
        "enabled": True,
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
    }
