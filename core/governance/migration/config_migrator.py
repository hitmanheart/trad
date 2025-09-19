#!/usr/bin/env python3
"""
配置迁移工具

将现有的服务配置格式转换为新的服务治理配置格式。
支持自动检测、转换和验证配置的完整性。
"""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from config.service_governance_validator import (
    create_default_service_governance_config,
    validate_service_governance_config,
)
from core.audit import AuditLogger
from core.data.data_service_registry import DataServiceRegistry
from core.services.background_service_manager import RestartPolicy, ServiceType


class ConfigMigrator:
    """配置迁移器

    负责将现有的各种服务配置格式转换为统一的服务治理配置。
    """

    def __init__(self, config_dir: str = None):
        self.config_dir = Path(config_dir) if config_dir else Path("config")
        self.logger = logging.getLogger(self.__class__.__name__)
        self.audit_logger = AuditLogger()

        # 服务类型映射
        self.service_type_mapping = {
            ServiceType.DATA_UPDATE_SCHEDULER: "data_scheduler",
            ServiceType.TRAINING_SCHEDULER: "training_scheduler",
            ServiceType.DATA_PROCESSOR: "data_processor",
            ServiceType.CUSTOM: "custom",
        }

        # 重启策略映射
        self.restart_policy_mapping = {
            RestartPolicy.NEVER: "never",
            RestartPolicy.ALWAYS: "always",
            RestartPolicy.ON_FAILURE: "on_failure",
            RestartPolicy.UNLESS_STOPPED: "unless_stopped",
        }

        self.logger.info("配置迁移器初始化完成")

    def migrate_all_configs(self) -> dict[str, Any]:
        """迁移所有配置

        Returns:
            Dict[str, Any]: 迁移后的完整服务治理配置
        """
        try:
            self.logger.info("开始迁移所有配置...")

            # 创建基础配置结构
            base_config = create_default_service_governance_config()
            migrated_config = {"service_governance": {**base_config, "services": {}}}
            self.logger.debug(f"初始配置结构: {list(migrated_config.keys())}")
            self.logger.debug(
                f"service_governance 内容: {list(migrated_config['service_governance'].keys())}"
            )

            # 迁移后台服务配置
            background_services = self._migrate_background_services()
            if background_services:
                migrated_config["service_governance"]["services"].update(background_services)

            # 迁移数据服务配置
            data_services = self._migrate_data_services()
            if data_services:
                migrated_config["service_governance"]["services"].update(data_services)

            # 迁移UI服务配置
            ui_services = self._migrate_ui_services()
            if ui_services:
                migrated_config["service_governance"]["services"].update(ui_services)

            # 迁移监控配置
            monitoring_config = self._migrate_monitoring_config()
            if monitoring_config:
                migrated_config["service_governance"]["health_monitoring"].update(monitoring_config)

            # 验证迁移后的配置
            self.logger.debug(f"验证前的配置结构: {list(migrated_config.keys())}")
            is_valid, errors = validate_service_governance_config(
                migrated_config["service_governance"]
            )
            if not is_valid:
                self.logger.warning(f"迁移后的配置验证失败: {errors}")
                # 使用默认配置补充缺失项
                migrated_config = self._fix_config_errors(migrated_config, errors)
                self.logger.debug(f"修复后的配置结构: {list(migrated_config.keys())}")

                # 再次验证修复后的配置
                is_valid, errors = validate_service_governance_config(
                    migrated_config["service_governance"]
                )
                if is_valid:
                    self.logger.info("配置修复成功，验证通过")
                else:
                    self.logger.error(f"配置修复后仍然验证失败: {errors}")

            # 记录迁移审计
            self.audit_logger.log(
                stage="config_migration",
                event="migration_completed",
                data={
                    "total_services": len(migrated_config["service_governance"]["services"]),
                    "migration_time": datetime.now().isoformat(),
                    "validation_passed": is_valid,
                    "errors_fixed": len(errors) if not is_valid else 0,
                },
            )

            self.logger.info(
                f"配置迁移完成，共迁移 "
                f"{len(migrated_config['service_governance']['services'])} 个服务"
            )
            return migrated_config

        except Exception as e:
            self.logger.error(f"配置迁移失败: {e}")
            # 返回包含 service_governance 键的默认配置结构
            base_config = create_default_service_governance_config()
            return {"service_governance": {**base_config, "services": {}}}

    def _migrate_background_services(self) -> dict[str, dict[str, Any]]:
        """迁移后台服务配置

        Returns:
            Dict[str, Dict[str, Any]]: 迁移后的后台服务配置
        """
        try:
            services = {}

            # 从BackgroundServiceManager获取默认服务配置
            default_services = {
                "data_update_scheduler": {
                    "service_type": "data_scheduler",
                    "display_name": "数据更新调度器",
                    "auto_start": True,
                    "dependencies": [],
                    "restart_policy": "on_failure",
                    "max_restart_attempts": 3,
                    "restart_delay": 30,
                    "startup_timeout": 60,
                    "shutdown_timeout": 30,
                    "health_check": {"enabled": True, "interval": 30, "timeout": 10, "retries": 3},
                    "resources": {"cpu_limit": 1.0, "memory_limit": "512MB"},
                },
                "training_scheduler": {
                    "service_type": "training_scheduler",
                    "display_name": "训练调度器",
                    "auto_start": True,
                    "dependencies": ["data_update_scheduler"],
                    "restart_policy": "on_failure",
                    "max_restart_attempts": 3,
                    "restart_delay": 60,
                    "startup_timeout": 120,
                    "shutdown_timeout": 60,
                    "health_check": {"enabled": True, "interval": 60, "timeout": 15, "retries": 2},
                    "resources": {"cpu_limit": 2.0, "memory_limit": "1GB"},
                },
                "catalog_refresh_service": {
                    "service_type": "data_processor",
                    "display_name": "目录刷新服务",
                    "auto_start": True,
                    "dependencies": [],
                    "restart_policy": "always",
                    "max_restart_attempts": 5,
                    "restart_delay": 10,
                    "startup_timeout": 30,
                    "shutdown_timeout": 15,
                    "health_check": {"enabled": True, "interval": 120, "timeout": 5, "retries": 3},
                    "resources": {"cpu_limit": 0.5, "memory_limit": "256MB"},
                },
            }

            services.update(default_services)

            # 尝试从配置文件加载额外的服务配置
            config_file = self.config_dir / "services.json"
            if config_file.exists():
                try:
                    with open(config_file, encoding="utf-8") as f:
                        additional_services = json.load(f)

                    # 转换格式并合并
                    for service_id, config in additional_services.items():
                        converted_config = self._convert_legacy_service_config(config)
                        if converted_config:
                            services[service_id] = converted_config

                except Exception as e:
                    self.logger.warning(f"加载额外服务配置失败: {e}")

            self.logger.info(f"迁移了 {len(services)} 个后台服务配置")
            return services

        except Exception as e:
            self.logger.error(f"迁移后台服务配置失败: {e}")
            return {}

    def _migrate_data_services(self) -> dict[str, dict[str, Any]]:
        """迁移数据服务配置

        Returns:
            Dict[str, Dict[str, Any]]: 迁移后的数据服务配置
        """
        try:
            services = {}

            # 从DataServiceRegistry获取已注册的服务
            registry = DataServiceRegistry()
            registered_services = registry.get_all_services()

            for service_id, service_info in registered_services.items():
                try:
                    # 转换数据服务配置
                    config = {
                        "service_type": "data_service",
                        "display_name": f"数据服务: {service_info.service_type}",
                        "auto_start": False,  # 数据服务通常按需启动
                        "dependencies": service_info.dependencies or [],
                        "restart_policy": "on_failure",
                        "max_restart_attempts": 2,
                        "restart_delay": 15,
                        "startup_timeout": 30,
                        "shutdown_timeout": 15,
                        "health_check": {
                            "enabled": True,
                            "interval": 60,
                            "timeout": 10,
                            "retries": 2,
                        },
                        "resources": {"cpu_limit": 0.5, "memory_limit": "256MB"},
                        "data_types": [dt.value for dt in service_info.data_types],
                        "priority": service_info.priority,
                    }

                    # 合并自定义配置
                    if service_info.config:
                        config.update(service_info.config)

                    services[service_id] = config

                except Exception as e:
                    self.logger.warning(f"转换数据服务配置失败 {service_id}: {e}")

            self.logger.info(f"迁移了 {len(services)} 个数据服务配置")
            return services

        except Exception as e:
            self.logger.error(f"迁移数据服务配置失败: {e}")
            return {}

    def _migrate_ui_services(self) -> dict[str, dict[str, Any]]:
        """迁移UI服务配置

        Returns:
            Dict[str, Dict[str, Any]]: 迁移后的UI服务配置
        """
        try:
            services = {}

            # UI服务通常是轻量级的，提供基本配置模板
            ui_service_template = {
                "service_type": "ui_service",
                "auto_start": False,
                "dependencies": [],
                "restart_policy": "never",
                "max_restart_attempts": 0,
                "startup_timeout": 10,
                "shutdown_timeout": 5,
                "health_check": {"enabled": False},
                "resources": {"cpu_limit": 0.1, "memory_limit": "64MB"},
            }

            # 预定义一些常见的UI服务
            common_ui_services = {
                "ui_data_service": {
                    **ui_service_template,
                    "display_name": "UI数据服务",
                    "dependencies": ["data_update_scheduler"],
                },
                "ui_chart_service": {**ui_service_template, "display_name": "UI图表服务"},
                "ui_notification_service": {**ui_service_template, "display_name": "UI通知服务"},
            }

            services.update(common_ui_services)

            self.logger.info(f"迁移了 {len(services)} 个UI服务配置")
            return services

        except Exception as e:
            self.logger.error(f"迁移UI服务配置失败: {e}")
            return {}

    def _migrate_monitoring_config(self) -> dict[str, Any]:
        """迁移监控配置

        Returns:
            Dict[str, Any]: 迁移后的监控配置
        """
        try:
            # 从现有配置推断监控设置
            monitoring_config = {
                "global_health_check_interval": 30,
                "health_check_timeout": 10,
                "max_consecutive_failures": 3,
                "notification_enabled": True,
                "metrics_collection": {"enabled": True, "interval": 60, "retention_days": 7},
                "alerting": {
                    "enabled": True,
                    "channels": ["log"],
                    "severity_levels": ["error", "warning"],
                },
            }

            # 尝试从现有配置文件加载
            config_file = self.config_dir / "monitoring.json"
            if config_file.exists():
                try:
                    with open(config_file, encoding="utf-8") as f:
                        existing_config = json.load(f)
                    monitoring_config.update(existing_config)
                except Exception as e:
                    self.logger.warning(f"加载现有监控配置失败: {e}")

            self.logger.info("监控配置迁移完成")
            return monitoring_config

        except Exception as e:
            self.logger.error(f"迁移监控配置失败: {e}")
            return {}

    def _convert_legacy_service_config(
        self, legacy_config: dict[str, Any]
    ) -> dict[str, Any] | None:
        """转换遗留服务配置格式

        Args:
            legacy_config: 遗留配置

        Returns:
            Optional[Dict[str, Any]]: 转换后的配置
        """
        try:
            # 基础配置转换
            converted = {
                "service_type": legacy_config.get("type", "custom"),
                "display_name": legacy_config.get("name", "未知服务"),
                "auto_start": legacy_config.get("auto_start", False),
                "dependencies": legacy_config.get("dependencies", []),
                "startup_timeout": legacy_config.get("startup_timeout", 60),
                "shutdown_timeout": legacy_config.get("shutdown_timeout", 30),
            }

            # 重启策略转换
            restart_policy = legacy_config.get("restart_policy")
            if isinstance(restart_policy, RestartPolicy):
                # 处理枚举类型
                converted["restart_policy"] = self.restart_policy_mapping.get(
                    restart_policy, "on_failure"
                )
            elif isinstance(restart_policy, str) and restart_policy in [
                "never",
                "always",
                "on_failure",
                "unless_stopped",
            ]:
                # 处理字符串类型
                converted["restart_policy"] = restart_policy
            else:
                converted["restart_policy"] = "on_failure"

            # 重启配置
            converted["max_restart_attempts"] = legacy_config.get("max_restarts", 3)
            converted["restart_delay"] = legacy_config.get("restart_delay", 30)

            # 健康检查配置
            health_config = legacy_config.get("health_check", {})
            converted["health_check"] = {
                "enabled": health_config.get("enabled", True),
                "interval": health_config.get("interval", 30),
                "timeout": health_config.get("timeout", 10),
                "retries": health_config.get("retries", 3),
            }

            # 资源配置
            resources = legacy_config.get("resources", {})
            converted["resources"] = {
                "cpu_limit": resources.get("cpu", 1.0),
                "memory_limit": resources.get("memory", "512MB"),
            }

            return converted

        except Exception as e:
            self.logger.error(f"转换遗留服务配置失败: {e}")
            return None

    def _fix_config_errors(self, config: dict[str, Any], errors: list[str]) -> dict[str, Any]:
        """修复配置错误

        Args:
            config: 有错误的配置
            errors: 错误列表

        Returns:
            Dict[str, Any]: 修复后的配置
        """
        try:
            # 创建默认配置作为基础
            base_config = create_default_service_governance_config()
            default_config = {"service_governance": {**base_config, "services": {}}}

            # 深度合并配置，优先使用迁移的配置，缺失项用默认值补充
            fixed_config = self._deep_merge_configs(default_config, config)

            self.logger.info(f"修复了 {len(errors)} 个配置错误")
            return fixed_config

        except Exception as e:
            self.logger.error(f"修复配置错误失败: {e}")
            base_config = create_default_service_governance_config()
            return {"service_governance": {**base_config, "services": {}}}

    def _deep_merge_configs(self, base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
        """深度合并配置

        Args:
            base: 基础配置
            override: 覆盖配置

        Returns:
            Dict[str, Any]: 合并后的配置
        """
        result = base.copy()

        for key, value in override.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = self._deep_merge_configs(result[key], value)
            else:
                result[key] = value

        return result

    def save_migrated_config(self, config: dict[str, Any], output_file: str = None) -> bool:
        """保存迁移后的配置

        Args:
            config: 迁移后的配置
            output_file: 输出文件路径

        Returns:
            bool: 保存是否成功
        """
        try:
            if not output_file:
                output_file = self.config_dir / "service_governance_migrated.json"
            else:
                output_file = Path(output_file)

            # 确保目录存在
            output_file.parent.mkdir(parents=True, exist_ok=True)

            # 保存配置
            with open(output_file, "w", encoding="utf-8") as f:
                json.dump(config, f, indent=2, ensure_ascii=False)

            self.logger.info(f"迁移后的配置已保存到: {output_file}")

            # 记录审计
            self.audit_logger.log(
                stage="config_save",
                event="config_saved",
                data={
                    "output_file": str(output_file),
                    "config_size": len(json.dumps(config)),
                    "timestamp": datetime.now().isoformat(),
                },
            )

            return True

        except Exception as e:
            self.logger.error(f"保存迁移配置失败: {e}")
            return False

    def create_migration_report(self, config: dict[str, Any]) -> dict[str, Any]:
        """创建迁移报告

        Args:
            config: 迁移后的配置

        Returns:
            Dict[str, Any]: 迁移报告
        """
        try:
            services = config.get("service_governance", {}).get("services", {})

            # 按服务类型统计
            service_types = {}
            for _service_id, service_config in services.items():
                service_type = service_config.get("service_type", "unknown")
                service_types[service_type] = service_types.get(service_type, 0) + 1

            # 统计自动启动服务
            auto_start_count = sum(1 for s in services.values() if s.get("auto_start", False))

            # 统计依赖关系
            total_dependencies = sum(len(s.get("dependencies", [])) for s in services.values())

            report = {
                "migration_summary": {
                    "total_services": len(services),
                    "auto_start_services": auto_start_count,
                    "total_dependencies": total_dependencies,
                    "service_types": service_types,
                },
                "health_monitoring": {
                    "enabled_services": sum(
                        1
                        for s in services.values()
                        if s.get("health_check", {}).get("enabled", False)
                    ),
                    "global_settings": config.get("service_governance", {}).get(
                        "health_monitoring", {}
                    ),
                },
                "migration_metadata": {
                    "migration_time": datetime.now().isoformat(),
                    "migrator_version": "1.0.0",
                    "config_version": config.get("service_governance", {}).get("version", "1.0"),
                },
            }

            return report

        except Exception as e:
            self.logger.error(f"创建迁移报告失败: {e}")
            return {"error": str(e)}
