#!/usr/bin/env python3
"""
配置迁移工具测试

测试配置迁移器的各种功能，包括配置转换、验证、错误处理等。
"""

import json
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch

from config.service_governance_validator import validate_service_governance_config
from core.governance.migration.config_migrator import ConfigMigrator
from core.services.background_service_manager import RestartPolicy


class TestConfigMigrator:
    """配置迁移器测试类"""

    def setup_method(self):
        """测试前置设置"""
        self.temp_dir = tempfile.mkdtemp()
        self.config_dir = Path(self.temp_dir) / "config"
        self.config_dir.mkdir(parents=True, exist_ok=True)

        self.migrator = ConfigMigrator(str(self.config_dir))

    def teardown_method(self):
        """测试后置清理"""
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_migrator_initialization(self):
        """测试迁移器初始化"""
        assert self.migrator.config_dir == self.config_dir
        assert hasattr(self.migrator, "service_type_mapping")
        assert hasattr(self.migrator, "restart_policy_mapping")
        assert hasattr(self.migrator, "logger")
        assert hasattr(self.migrator, "audit_logger")

    def test_migrate_all_configs_default(self):
        """测试迁移所有配置 - 默认情况"""
        config = self.migrator.migrate_all_configs()

        # 验证基本结构
        assert "service_governance" in config
        assert "services" in config["service_governance"]
        assert "health_monitoring" in config["service_governance"]

        # 验证配置有效性
        is_valid, errors = validate_service_governance_config(config["service_governance"])
        assert is_valid, f"迁移后的配置无效: {errors}"

        # 验证默认服务存在
        services = config["service_governance"]["services"]
        expected_services = [
            "data_update_scheduler",
            "training_scheduler",
            "catalog_refresh_service",
        ]

        for service_id in expected_services:
            assert service_id in services, f"缺少默认服务: {service_id}"

    def test_migrate_background_services(self):
        """测试迁移后台服务配置"""
        services = self.migrator._migrate_background_services()

        # 验证返回的服务配置
        assert isinstance(services, dict)
        assert len(services) >= 3  # 至少包含3个默认服务

        # 验证数据更新调度器配置
        data_scheduler = services.get("data_update_scheduler")
        assert data_scheduler is not None
        assert data_scheduler["service_type"] == "data_scheduler"
        assert data_scheduler["auto_start"] is True
        assert "health_check" in data_scheduler
        assert "resources" in data_scheduler

        # 验证训练调度器配置
        training_scheduler = services.get("training_scheduler")
        assert training_scheduler is not None
        assert training_scheduler["service_type"] == "training_scheduler"
        assert "data_update_scheduler" in training_scheduler["dependencies"]

    def test_migrate_background_services_with_additional_config(self):
        """测试迁移后台服务配置 - 包含额外配置文件"""
        # 创建额外的服务配置文件
        additional_config = {
            "custom_service": {
                "type": "custom",
                "name": "自定义服务",
                "auto_start": False,
                "dependencies": ["data_update_scheduler"],
                "restart_policy": "on_failure",
                "max_restarts": 5,
                "health_check": {"enabled": True, "interval": 45},
            }
        }

        config_file = self.config_dir / "services.json"
        with open(config_file, "w", encoding="utf-8") as f:
            json.dump(additional_config, f)

        services = self.migrator._migrate_background_services()

        # 验证额外服务被正确迁移
        assert "custom_service" in services
        custom_service = services["custom_service"]
        assert custom_service["service_type"] == "custom"
        assert custom_service["display_name"] == "自定义服务"
        assert custom_service["auto_start"] is False
        assert "data_update_scheduler" in custom_service["dependencies"]

    @patch("core.governance.migration.config_migrator.DataServiceRegistry")
    def test_migrate_data_services(self, mock_registry_class):
        """测试迁移数据服务配置"""
        # 模拟数据服务注册表
        mock_registry = Mock()
        mock_registry_class.return_value = mock_registry

        # 模拟服务信息
        mock_service_info = Mock()
        mock_service_info.service_type = "test_data_service"
        mock_service_info.dependencies = ["data_update_scheduler"]
        mock_service_info.data_types = [Mock(value="stock_data")]
        mock_service_info.priority = 1
        mock_service_info.config = {"custom_param": "value"}

        mock_registry.get_all_services.return_value = {"test_data_service": mock_service_info}

        services = self.migrator._migrate_data_services()

        # 验证数据服务配置
        assert "test_data_service" in services
        service_config = services["test_data_service"]
        assert service_config["service_type"] == "data_service"
        assert service_config["auto_start"] is False  # 数据服务默认不自动启动
        assert "data_update_scheduler" in service_config["dependencies"]
        assert service_config["data_types"] == ["stock_data"]
        assert service_config["priority"] == 1
        assert service_config["custom_param"] == "value"

    def test_migrate_ui_services(self):
        """测试迁移UI服务配置"""
        services = self.migrator._migrate_ui_services()

        # 验证UI服务配置
        assert isinstance(services, dict)
        assert len(services) >= 3  # 至少包含3个预定义UI服务

        # 验证UI数据服务
        ui_data_service = services.get("ui_data_service")
        assert ui_data_service is not None
        assert ui_data_service["service_type"] == "ui_service"
        assert ui_data_service["auto_start"] is False
        assert ui_data_service["restart_policy"] == "never"
        assert "data_update_scheduler" in ui_data_service["dependencies"]

    def test_migrate_monitoring_config(self):
        """测试迁移监控配置"""
        monitoring_config = self.migrator._migrate_monitoring_config()

        # 验证监控配置结构
        assert isinstance(monitoring_config, dict)
        assert "global_health_check_interval" in monitoring_config
        assert "health_check_timeout" in monitoring_config
        assert "max_consecutive_failures" in monitoring_config
        assert "notification_enabled" in monitoring_config
        assert "metrics_collection" in monitoring_config
        assert "alerting" in monitoring_config

        # 验证默认值
        assert monitoring_config["global_health_check_interval"] == 30
        assert monitoring_config["health_check_timeout"] == 10
        assert monitoring_config["max_consecutive_failures"] == 3
        assert monitoring_config["notification_enabled"] is True

    def test_migrate_monitoring_config_with_existing_file(self):
        """测试迁移监控配置 - 包含现有配置文件"""
        # 创建现有监控配置文件
        existing_config = {"global_health_check_interval": 60, "custom_setting": "custom_value"}

        config_file = self.config_dir / "monitoring.json"
        with open(config_file, "w", encoding="utf-8") as f:
            json.dump(existing_config, f)

        monitoring_config = self.migrator._migrate_monitoring_config()

        # 验证现有配置被合并
        assert monitoring_config["global_health_check_interval"] == 60
        assert monitoring_config["custom_setting"] == "custom_value"
        # 验证默认配置仍然存在
        assert "health_check_timeout" in monitoring_config

    def test_convert_legacy_service_config(self):
        """测试转换遗留服务配置"""
        legacy_config = {
            "type": "custom",
            "name": "测试服务",
            "auto_start": True,
            "dependencies": ["service1", "service2"],
            "restart_policy": RestartPolicy.ALWAYS,
            "max_restarts": 5,
            "restart_delay": 45,
            "startup_timeout": 90,
            "shutdown_timeout": 45,
            "health_check": {"enabled": True, "interval": 60, "timeout": 15, "retries": 2},
            "resources": {"cpu": 2.0, "memory": "1GB"},
        }

        converted = self.migrator._convert_legacy_service_config(legacy_config)

        # 验证转换结果
        assert converted is not None
        assert converted["service_type"] == "custom"
        assert converted["display_name"] == "测试服务"
        assert converted["auto_start"] is True
        assert converted["dependencies"] == ["service1", "service2"]
        assert converted["restart_policy"] == "always"
        assert converted["max_restart_attempts"] == 5
        assert converted["restart_delay"] == 45
        assert converted["startup_timeout"] == 90
        assert converted["shutdown_timeout"] == 45

        # 验证健康检查配置
        health_check = converted["health_check"]
        assert health_check["enabled"] is True
        assert health_check["interval"] == 60
        assert health_check["timeout"] == 15
        assert health_check["retries"] == 2

        # 验证资源配置
        resources = converted["resources"]
        assert resources["cpu_limit"] == 2.0
        assert resources["memory_limit"] == "1GB"

    def test_convert_legacy_service_config_invalid(self):
        """测试转换无效的遗留服务配置"""
        # 测试空配置
        result = self.migrator._convert_legacy_service_config({})
        assert result is not None
        assert result["service_type"] == "custom"
        assert result["display_name"] == "未知服务"

        # 测试异常情况
        with patch.object(self.migrator.logger, "error") as mock_error:
            result = self.migrator._convert_legacy_service_config(None)
            assert result is None
            mock_error.assert_called_once()

    def test_fix_config_errors(self):
        """测试修复配置错误"""
        # 创建有错误的配置
        invalid_config = {
            "service_governance": {
                "services": {
                    "test_service": {
                        "service_type": "invalid_type"  # 无效的服务类型
                    }
                }
            }
        }

        errors = ["Invalid service type"]
        fixed_config = self.migrator._fix_config_errors(invalid_config, errors)

        # 验证配置被修复
        assert "service_governance" in fixed_config
        assert "health_monitoring" in fixed_config["service_governance"]

        # 验证修复后的配置有效
        is_valid, _ = validate_service_governance_config(fixed_config)
        assert is_valid

    def test_deep_merge_configs(self):
        """测试深度合并配置"""
        base_config = {
            "level1": {
                "level2": {"key1": "base_value1", "key2": "base_value2"},
                "key3": "base_value3",
            },
            "key4": "base_value4",
        }

        override_config = {
            "level1": {
                "level2": {
                    "key1": "override_value1",  # 覆盖
                    "key_new": "new_value",  # 新增
                },
                "key_new2": "new_value2",  # 新增
            },
            "key_new3": "new_value3",  # 新增
        }

        merged = self.migrator._deep_merge_configs(base_config, override_config)

        # 验证合并结果
        assert merged["level1"]["level2"]["key1"] == "override_value1"  # 被覆盖
        assert merged["level1"]["level2"]["key2"] == "base_value2"  # 保留
        assert merged["level1"]["level2"]["key_new"] == "new_value"  # 新增
        assert merged["level1"]["key3"] == "base_value3"  # 保留
        assert merged["level1"]["key_new2"] == "new_value2"  # 新增
        assert merged["key4"] == "base_value4"  # 保留
        assert merged["key_new3"] == "new_value3"  # 新增

    def test_save_migrated_config(self):
        """测试保存迁移后的配置"""
        config = {"service_governance": {"version": "1.0", "services": {}, "health_monitoring": {}}}

        output_file = self.config_dir / "test_output.json"
        result = self.migrator.save_migrated_config(config, str(output_file))

        # 验证保存成功
        assert result is True
        assert output_file.exists()

        # 验证文件内容
        with open(output_file, encoding="utf-8") as f:
            saved_config = json.load(f)

        assert saved_config == config

    def test_save_migrated_config_default_path(self):
        """测试保存迁移后的配置 - 使用默认路径"""
        config = {"test": "data"}

        result = self.migrator.save_migrated_config(config)

        # 验证保存成功
        assert result is True

        # 验证默认文件存在
        default_file = self.config_dir / "service_governance_migrated.json"
        assert default_file.exists()

    def test_create_migration_report(self):
        """测试创建迁移报告"""
        config = {
            "service_governance": {
                "version": "1.0",
                "services": {
                    "service1": {
                        "service_type": "data_scheduler",
                        "auto_start": True,
                        "dependencies": ["service2"],
                        "health_check": {"enabled": True},
                    },
                    "service2": {
                        "service_type": "data_scheduler",
                        "auto_start": False,
                        "dependencies": [],
                        "health_check": {"enabled": False},
                    },
                    "service3": {
                        "service_type": "ui_service",
                        "auto_start": True,
                        "dependencies": ["service1"],
                        "health_check": {"enabled": True},
                    },
                },
                "health_monitoring": {"global_health_check_interval": 30},
            }
        }

        report = self.migrator.create_migration_report(config)

        # 验证报告结构
        assert "migration_summary" in report
        assert "health_monitoring" in report
        assert "migration_metadata" in report

        # 验证迁移摘要
        summary = report["migration_summary"]
        assert summary["total_services"] == 3
        assert summary["auto_start_services"] == 2
        assert summary["total_dependencies"] == 2
        assert summary["service_types"]["data_scheduler"] == 2
        assert summary["service_types"]["ui_service"] == 1

        # 验证健康监控统计
        health_monitoring = report["health_monitoring"]
        assert health_monitoring["enabled_services"] == 2
        assert health_monitoring["global_settings"]["global_health_check_interval"] == 30

        # 验证元数据
        metadata = report["migration_metadata"]
        assert "migration_time" in metadata
        assert metadata["migrator_version"] == "1.0.0"
        assert metadata["config_version"] == "1.0"

    def test_create_migration_report_error_handling(self):
        """测试创建迁移报告 - 错误处理"""
        # 测试无效配置
        invalid_config = None

        with patch.object(self.migrator.logger, "error") as mock_error:
            report = self.migrator.create_migration_report(invalid_config)
            assert "error" in report
            mock_error.assert_called_once()


class TestConfigMigratorIntegration:
    """配置迁移器集成测试类"""

    def setup_method(self):
        """测试前置设置"""
        self.temp_dir = tempfile.mkdtemp()
        self.config_dir = Path(self.temp_dir) / "config"
        self.config_dir.mkdir(parents=True, exist_ok=True)

        self.migrator = ConfigMigrator(str(self.config_dir))

    def teardown_method(self):
        """测试后置清理"""
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    @patch("core.data.data_service_registry.DataServiceRegistry")
    def test_full_migration_workflow(self, mock_registry_class):
        """测试完整的迁移工作流程"""
        # 设置模拟数据服务注册表
        mock_registry = Mock()
        mock_registry_class.return_value = mock_registry
        mock_registry.get_all_services.return_value = {}

        # 创建一些配置文件
        services_config = {
            "custom_service": {"type": "custom", "name": "自定义服务", "auto_start": True}
        }

        monitoring_config = {
            "global_health_check_interval": 45,
            "custom_monitoring_setting": "value",
        }

        with open(self.config_dir / "services.json", "w", encoding="utf-8") as f:
            json.dump(services_config, f)

        with open(self.config_dir / "monitoring.json", "w", encoding="utf-8") as f:
            json.dump(monitoring_config, f)

        # 执行完整迁移
        migrated_config = self.migrator.migrate_all_configs()

        # 验证迁移结果
        assert migrated_config is not None
        is_valid, errors = validate_service_governance_config(migrated_config)
        assert is_valid, f"迁移后的配置无效: {errors}"

        # 验证服务配置
        services = migrated_config["service_governance"]["services"]
        assert "custom_service" in services
        assert "data_update_scheduler" in services
        assert "training_scheduler" in services

        # 验证监控配置
        health_monitoring = migrated_config["service_governance"]["health_monitoring"]
        assert health_monitoring["global_health_check_interval"] == 45
        assert health_monitoring["custom_monitoring_setting"] == "value"

        # 保存配置
        save_result = self.migrator.save_migrated_config(migrated_config)
        assert save_result is True

        # 创建报告
        report = self.migrator.create_migration_report(migrated_config)
        assert "migration_summary" in report
        assert (
            report["migration_summary"]["total_services"] >= 4
        )  # 至少包含3个默认服务 + 1个自定义服务

    def test_migration_with_validation_errors(self):
        """测试迁移过程中的验证错误处理"""
        # 创建会导致验证错误的配置
        invalid_services_config = {
            "invalid_service": {
                "type": "invalid_type",  # 无效类型
                "name": "无效服务",
            }
        }

        with open(self.config_dir / "services.json", "w", encoding="utf-8") as f:
            json.dump(invalid_services_config, f)

        # 模拟配置验证失败
        with patch(
            "core.governance.migration.config_migrator.validate_service_governance_config"
        ) as mock_validate:
            mock_validate.side_effect = [
                (False, ["Invalid service type"]),  # 第一次验证失败
                (True, []),  # 修复后验证成功
            ]

            migrated_config = self.migrator.migrate_all_configs()

            # 验证迁移仍然成功（通过修复机制）
            assert migrated_config is not None
            assert "service_governance" in migrated_config

            # 验证validate被调用了两次（原始验证 + 修复后验证）
            assert mock_validate.call_count == 2
