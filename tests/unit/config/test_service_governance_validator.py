#!/usr/bin/env python3
"""
服务治理配置验证器单元测试
"""

import pytest

from config.service_governance_validator import (
    ServiceGovernanceConfigValidator,
    ValidationError,
    create_default_service_governance_config,
    validate_service_governance_config,
)


class TestServiceGovernanceConfigValidator:
    """服务治理配置验证器测试"""

    def setup_method(self):
        """测试前准备"""
        self.validator = ServiceGovernanceConfigValidator()

    def test_valid_config(self):
        """测试有效配置"""
        config = {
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
                "data_orchestrator": {"enabled": True, "timeout": 300, "retry_count": 2}
            },
        }

        assert self.validator.validate(config) is True
        assert len(self.validator.get_errors()) == 0

    def test_empty_config(self):
        """测试空配置"""
        config = {}

        assert self.validator.validate(config) is True
        assert len(self.validator.get_errors()) == 0

    def test_invalid_health_monitoring_enabled(self):
        """测试无效的健康监控启用状态"""
        config = {
            "health_monitoring": {
                "enabled": "true"  # 应该是布尔值
            }
        }

        assert self.validator.validate(config) is False
        errors = self.validator.get_errors()
        assert len(errors) == 1
        assert "health_monitoring.enabled" in errors[0].field
        assert "必须是布尔值" in errors[0].message

    def test_invalid_health_monitoring_check_interval(self):
        """测试无效的健康监控检查间隔"""
        config = {
            "health_monitoring": {
                "check_interval": -10  # 应该是正数
            }
        }

        assert self.validator.validate(config) is False
        errors = self.validator.get_errors()
        assert len(errors) == 1
        assert "health_monitoring.check_interval" in errors[0].field
        assert "必须是正数" in errors[0].message

    def test_invalid_health_monitoring_timeout(self):
        """测试无效的健康监控超时时间"""
        config = {
            "health_monitoring": {
                "timeout": 0  # 应该是正数
            }
        }

        assert self.validator.validate(config) is False
        errors = self.validator.get_errors()
        assert len(errors) == 1
        assert "health_monitoring.timeout" in errors[0].field

    def test_invalid_health_monitoring_retry_count(self):
        """测试无效的健康监控重试次数"""
        config = {
            "health_monitoring": {
                "retry_count": -1  # 应该是非负整数
            }
        }

        assert self.validator.validate(config) is False
        errors = self.validator.get_errors()
        assert len(errors) == 1
        assert "health_monitoring.retry_count" in errors[0].field
        assert "必须是非负整数" in errors[0].message

    def test_invalid_health_monitoring_alert_threshold(self):
        """测试无效的健康监控告警阈值"""
        config = {
            "health_monitoring": {
                "alert_threshold": 0  # 应该是正整数
            }
        }

        assert self.validator.validate(config) is False
        errors = self.validator.get_errors()
        assert len(errors) == 1
        assert "health_monitoring.alert_threshold" in errors[0].field
        assert "必须是正整数" in errors[0].message

    def test_invalid_service_orchestration_startup_timeout(self):
        """测试无效的服务编排启动超时"""
        config = {
            "service_orchestration": {
                "startup_timeout": -60  # 应该是正数
            }
        }

        assert self.validator.validate(config) is False
        errors = self.validator.get_errors()
        assert len(errors) == 1
        assert "service_orchestration.startup_timeout" in errors[0].field

    def test_invalid_service_orchestration_max_concurrent_operations(self):
        """测试无效的服务编排最大并发操作数"""
        config = {
            "service_orchestration": {
                "max_concurrent_operations": 0  # 应该是正整数
            }
        }

        assert self.validator.validate(config) is False
        errors = self.validator.get_errors()
        assert len(errors) == 1
        assert "service_orchestration.max_concurrent_operations" in errors[0].field

    def test_invalid_audit_logging_log_level(self):
        """测试无效的审计日志级别"""
        config = {
            "audit_logging": {
                "log_level": "INVALID"  # 应该是有效的日志级别
            }
        }

        assert self.validator.validate(config) is False
        errors = self.validator.get_errors()
        assert len(errors) == 1
        assert "audit_logging.log_level" in errors[0].field
        assert "必须是有效的日志级别" in errors[0].message

    def test_invalid_audit_logging_retention_days(self):
        """测试无效的审计日志保留天数"""
        config = {
            "audit_logging": {
                "retention_days": -30  # 应该是正整数
            }
        }

        assert self.validator.validate(config) is False
        errors = self.validator.get_errors()
        assert len(errors) == 1
        assert "audit_logging.retention_days" in errors[0].field

    def test_invalid_service_adapter_config(self):
        """测试无效的服务适配器配置"""
        config = {
            "service_adapters": {
                "data_orchestrator": "invalid"  # 应该是字典
            }
        }

        assert self.validator.validate(config) is False
        errors = self.validator.get_errors()
        assert len(errors) == 1
        assert "service_adapters.data_orchestrator" in errors[0].field
        assert "适配器配置必须是字典" in errors[0].message

    def test_invalid_service_adapter_timeout(self):
        """测试无效的服务适配器超时时间"""
        config = {
            "service_adapters": {
                "data_orchestrator": {
                    "timeout": -300  # 应该是正数
                }
            }
        }

        assert self.validator.validate(config) is False
        errors = self.validator.get_errors()
        assert len(errors) == 1
        assert "service_adapters.data_orchestrator.timeout" in errors[0].field

    def test_multiple_errors(self):
        """测试多个错误"""
        config = {
            "health_monitoring": {
                "enabled": "true",  # 错误1
                "check_interval": -10,  # 错误2
            },
            "audit_logging": {
                "log_level": "INVALID"  # 错误3
            },
        }

        assert self.validator.validate(config) is False
        errors = self.validator.get_errors()
        assert len(errors) == 3

    def test_validation_error_str(self):
        """测试验证错误字符串表示"""
        error = ValidationError("test.field", "测试错误", "invalid_value")
        error_str = str(error)

        assert "test.field" in error_str
        assert "测试错误" in error_str
        assert "invalid_value" in error_str

    def test_validation_error_str_without_value(self):
        """测试没有值的验证错误字符串表示"""
        error = ValidationError("test.field", "测试错误")
        error_str = str(error)

        assert "test.field" in error_str
        assert "测试错误" in error_str
        assert "当前值" not in error_str


class TestValidationFunctions:
    """验证函数测试"""

    def test_validate_service_governance_config_valid(self):
        """测试验证有效配置的便捷函数"""
        config = create_default_service_governance_config()

        is_valid, errors = validate_service_governance_config(config)

        assert is_valid is True
        assert len(errors) == 0

    def test_validate_service_governance_config_invalid(self):
        """测试验证无效配置的便捷函数"""
        config = {
            "health_monitoring": {
                "enabled": "true"  # 应该是布尔值
            }
        }

        is_valid, errors = validate_service_governance_config(config)

        assert is_valid is False
        assert len(errors) == 1
        assert "health_monitoring.enabled" in errors[0]

    def test_create_default_service_governance_config(self):
        """测试创建默认配置"""
        config = create_default_service_governance_config()

        # 验证配置结构
        assert "enabled" in config
        assert "health_monitoring" in config
        assert "service_orchestration" in config
        assert "audit_logging" in config
        assert "service_adapters" in config

        # 验证健康监控配置
        health_config = config["health_monitoring"]
        assert "enabled" in health_config
        assert "check_interval" in health_config
        assert "timeout" in health_config
        assert "retry_count" in health_config
        assert "alert_threshold" in health_config

        # 验证服务编排配置
        orchestration_config = config["service_orchestration"]
        assert "enabled" in orchestration_config
        assert "startup_timeout" in orchestration_config
        assert "shutdown_timeout" in orchestration_config
        assert "dependency_timeout" in orchestration_config
        assert "max_concurrent_operations" in orchestration_config

        # 验证审计日志配置
        audit_config = config["audit_logging"]
        assert "enabled" in audit_config
        assert "log_level" in audit_config
        assert "retention_days" in audit_config
        assert "batch_size" in audit_config
        assert "flush_interval" in audit_config

        # 验证服务适配器配置
        adapters_config = config["service_adapters"]
        assert "data_orchestrator" in adapters_config
        assert "unified_data_downloader" in adapters_config
        assert "data_operation_service" in adapters_config

        # 验证默认配置是有效的
        is_valid, errors = validate_service_governance_config(config)
        assert is_valid is True
        assert len(errors) == 0


if __name__ == "__main__":
    pytest.main([__file__])
