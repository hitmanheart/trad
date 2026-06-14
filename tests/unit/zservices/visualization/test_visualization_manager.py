"""
可视化管理器单元测试

测试可视化管理器的初始化、配置管理和核心功能。
"""

import unittest
from unittest.mock import Mock, patch

from tests.base.base_test_case import BaseTestCase
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager
from zservices.visualization.visualization_manager import VisualizationManager
from zservices.visualization.visualization_service import VisualizationService


class TestVisualizationManager(BaseTestCase):
    """可视化管理器单元测试"""

    def setup_method(self, method=None) -> None:
        """测试前设置"""
        super().setup_method(method)

        # 创建测试配置
        self.test_config = {
            "service_config": {
                "theme": {
                    "primary_color": "#1f77b4",
                    "background_color": "#ffffff",
                },
                "charts": {
                    "default_width": 800,
                    "default_height": 600,
                },
                "cache": {
                    "enabled": True,
                    "ttl": 300,
                },
            },
            "performance_monitoring": {
                "enabled": True,
                "metrics_interval": 60,
            },
            "health_check": {
                "enabled": True,
                "check_interval": 30,
            },
            "cache_management": {
                "auto_cleanup": True,
                "cleanup_interval": 300,
            },
        }

        # 创建模拟配置管理器
        self.mock_config_manager = Mock()
        self.mock_config_manager.get_config.return_value = self.test_config

    def test_manager_inheritance(self):
        """测试管理器继承关系"""
        manager = VisualizationManager(config_manager=self.mock_config_manager)

        # 验证继承关系
        self.assertIsInstance(manager, UnifiedBaseManager)
        self.assertIsInstance(manager, VisualizationManager)

    def test_manager_initialization_default(self):
        """测试管理器默认初始化"""
        manager = VisualizationManager()

        # 验证初始化状态
        self.assertTrue(manager.is_initialized)
        self.assertEqual(manager.manager_name, "visualization_manager")
        self.assertIsNotNone(manager._logger)

    def test_manager_initialization_with_config(self):
        """测试管理器带配置初始化"""
        manager = VisualizationManager(
            config=self.test_config,
            config_manager=self.mock_config_manager,
        )

        # 验证初始化状态
        self.assertTrue(manager.is_initialized)
        self.assertIsNotNone(manager._visualization_service)

    def test_get_default_config(self):
        """测试获取默认配置"""
        manager = VisualizationManager()
        default_config = manager._get_default_config()

        # 验证默认配置结构
        self.assertIsInstance(default_config, dict)
        self.assertIn("service_config", default_config)
        self.assertIn("performance_monitoring", default_config)
        self.assertIn("health_check", default_config)
        self.assertIn("cache_management", default_config)

        # 验证默认值
        self.assertTrue(default_config["performance_monitoring"]["enabled"])
        self.assertTrue(default_config["health_check"]["enabled"])
        self.assertTrue(default_config["cache_management"]["auto_cleanup"])

    def test_initialize_visualization_service_success(self):
        """测试成功初始化可视化服务"""
        manager = VisualizationManager(config=self.test_config)

        # 验证服务初始化
        self.assertIsNotNone(manager._visualization_service)
        self.assertIsInstance(manager._visualization_service, VisualizationService)

    def test_initialize_visualization_service_failure(self):
        """测试初始化可视化服务失败"""
        # 模拟服务创建失败
        with patch(
            "zservices.visualization.visualization_service.VisualizationService"
        ) as mock_service:
            mock_service.side_effect = RuntimeError("服务创建失败")

            with patch.object(VisualizationManager, "_logger") as mock_logger:
                manager = VisualizationManager(config=self.test_config)

                # 验证错误处理
                self.assertIsNone(manager._visualization_service)
                mock_logger.error.assert_called()

    def test_validate_config_logs_missing_required_key(self):
        """测试缺少必需配置项时记录告警"""
        manager = VisualizationManager(config=self.test_config)
        manager._config = {
            "service_config": {},
            "performance_monitoring": {},
            "health_check": {},
        }

        with patch.object(manager._logger, "warning") as mock_warning:
            is_valid = manager._validate_config()

        self.assertFalse(is_valid)
        mock_warning.assert_called_once_with("缺少必需的配置项: %s", "cache_management")

    def test_get_visualization_service_success(self):
        """测试成功获取可视化服务"""
        manager = VisualizationManager(config=self.test_config)

        # 获取服务
        service = manager.get_visualization_service()

        # 验证服务
        self.assertIsNotNone(service)
        self.assertIsInstance(service, VisualizationService)

    def test_get_visualization_service_not_initialized(self):
        """测试获取未初始化的可视化服务"""
        manager = VisualizationManager()
        manager._visualization_service = None

        # 获取服务应该返回 None
        service = manager.get_visualization_service()
        self.assertIsNone(service)

    def test_render_evolution_chart_success(self):
        """测试成功渲染进化图表"""
        manager = VisualizationManager(config=self.test_config)

        # 模拟可视化服务
        mock_service = Mock()
        mock_service.render_evolution_chart.return_value = {"chart": "evolution_data"}
        manager._visualization_service = mock_service

        # 渲染图表
        result = manager.render_evolution_chart(
            evolution_data={"generation": 1, "fitness": 0.8},
            chart_type="line",
        )

        # 验证结果
        self.assertEqual(result, {"chart": "evolution_data"})
        mock_service.render_evolution_chart.assert_called_once_with(
            evolution_data={"generation": 1, "fitness": 0.8},
            chart_type="line",
        )

    def test_render_evolution_chart_service_not_available(self):
        """测试渲染进化图表时服务不可用"""
        manager = VisualizationManager()
        manager._visualization_service = None

        # 渲染图表应该返回 None
        result = manager.render_evolution_chart(evolution_data={"generation": 1, "fitness": 0.8})
        self.assertIsNone(result)

    def test_render_system_dashboard_success(self):
        """测试成功渲染系统仪表盘"""
        manager = VisualizationManager(config=self.test_config)

        # 模拟可视化服务
        mock_service = Mock()
        mock_service.render_system_dashboard.return_value = {"dashboard": "system_data"}
        manager._visualization_service = mock_service

        # 渲染仪表盘
        result = manager.render_system_dashboard(system_metrics={"cpu": 80, "memory": 60})

        # 验证结果
        self.assertEqual(result, {"dashboard": "system_data"})
        mock_service.render_system_dashboard.assert_called_once_with(
            system_metrics={"cpu": 80, "memory": 60}
        )

    def test_export_chart_success(self):
        """测试成功导出图表"""
        manager = VisualizationManager(config=self.test_config)

        # 模拟可视化服务
        mock_service = Mock()
        mock_service.export_chart.return_value = True
        manager._visualization_service = mock_service

        # 导出图表
        result = manager.export_chart(
            chart_data={"data": "test"},
            file_path="test.png",
            format="png",
        )

        # 验证结果
        self.assertTrue(result)
        mock_service.export_chart.assert_called_once_with(
            chart_data={"data": "test"},
            file_path="test.png",
            format="png",
        )

    def test_clear_cache_success(self):
        """测试成功清理缓存"""
        manager = VisualizationManager(config=self.test_config)

        # 模拟可视化服务
        mock_service = Mock()
        mock_service.clear_cache.return_value = True
        manager._visualization_service = mock_service

        # 清理缓存
        result = manager.clear_cache()

        # 验证结果
        self.assertTrue(result)
        mock_service.clear_cache.assert_called_once()

    def test_render_chart_logs_success(self):
        """测试渲染图表成功时记录日志"""
        manager = VisualizationManager(config=self.test_config)
        mock_service = Mock()
        mock_service.render_chart.return_value = {"chart": "ok"}
        manager._visualization_service = mock_service

        with patch.object(manager._logger, "info") as mock_info:
            result = manager.render_chart("line", {"value": 1})

        self.assertEqual(result, {"chart": "ok"})
        mock_info.assert_called_once_with("图表渲染成功: %s", "line")

    def test_render_chart_logs_failure(self):
        """测试渲染图表失败时记录错误日志"""
        manager = VisualizationManager(config=self.test_config)
        mock_service = Mock()
        mock_service.render_chart.side_effect = RuntimeError("render boom")
        manager._visualization_service = mock_service

        with patch.object(manager._logger, "error") as mock_error:
            result = manager.render_chart("line", {"value": 1})

        self.assertIsNone(result)
        mock_error.assert_called_once()
        args = mock_error.call_args[0]
        self.assertEqual(args[0], "图表渲染失败: %s, 错误: %s")
        self.assertEqual(args[1], "line")
        self.assertEqual(str(args[2]), "render boom")

    def test_get_service_status_success(self):
        """测试成功获取服务状态"""
        manager = VisualizationManager(config=self.test_config)

        # 模拟可视化服务
        mock_service = Mock()
        mock_service.get_service_status.return_value = {
            "service_name": "visualization_service",
            "status": "running",
            "uptime": 3600,
        }
        manager._visualization_service = mock_service

        # 获取服务状态
        status = manager.get_service_status()

        # 验证状态
        self.assertIsInstance(status, dict)
        self.assertIn("manager_name", status)
        self.assertIn("service_status", status)
        self.assertIn("component_status", status)
        self.assertIn("performance_metrics", status)

    def test_get_service_status_service_not_available(self):
        """测试获取服务状态时服务不可用"""
        manager = VisualizationManager()
        manager._visualization_service = None

        # 获取服务状态
        status = manager.get_service_status()

        # 验证状态
        self.assertIsInstance(status, dict)
        self.assertEqual(status["service_status"], "not_available")

    def test_get_service_status_logs_status_failure(self):
        """测试获取服务状态失败时记录错误日志"""
        manager = VisualizationManager(config=self.test_config)
        mock_service = Mock()
        mock_service.get_service_status.side_effect = TypeError("status boom")
        manager._visualization_service = mock_service

        with patch.object(manager._logger, "error") as mock_error:
            status = manager.get_service_status()

        self.assertEqual(status["service_status"], {"error": "status boom"})
        mock_error.assert_called_once()
        args = mock_error.call_args[0]
        self.assertEqual(args[0], "获取可视化服务状态失败: %s")
        self.assertEqual(str(args[1]), "status boom")

    def test_update_performance_metrics(self):
        """测试更新性能指标"""
        manager = VisualizationManager(config=self.test_config)

        # 初始化性能指标
        initial_metrics = manager._performance_metrics.copy()

        # 更新性能指标
        manager._update_performance_metrics()

        # 验证指标更新
        updated_metrics = manager._performance_metrics
        self.assertGreater(updated_metrics["last_update"], initial_metrics["last_update"])

    def test_update_component_status(self):
        """测试更新组件状态"""
        manager = VisualizationManager(config=self.test_config)

        # 模拟可视化服务
        mock_service = Mock()
        mock_service.is_initialized = True
        manager._visualization_service = mock_service

        # 更新组件状态
        manager._update_component_status()

        # 验证状态更新
        self.assertEqual(manager._component_status["visualization_service"], "running")

    def test_update_component_status_service_not_available(self):
        """测试更新组件状态时服务不可用"""
        manager = VisualizationManager()
        manager._visualization_service = None

        # 更新组件状态
        manager._update_component_status()

        # 验证状态更新
        self.assertEqual(manager._component_status["visualization_service"], "not_available")

    def test_health_check_enabled(self):
        """测试启用健康检查"""
        config = self.test_config.copy()
        config["health_check"]["enabled"] = True

        manager = VisualizationManager(config=config)

        # 验证健康检查配置
        self.assertTrue(manager._config["health_check"]["enabled"])

    def test_health_check_disabled(self):
        """测试禁用健康检查"""
        config = self.test_config.copy()
        config["health_check"]["enabled"] = False

        manager = VisualizationManager(config=config)

        # 验证健康检查配置
        self.assertFalse(manager._config["health_check"]["enabled"])

    def test_performance_monitoring_enabled(self):
        """测试启用性能监控"""
        config = self.test_config.copy()
        config["performance_monitoring"]["enabled"] = True

        manager = VisualizationManager(config=config)

        # 验证性能监控配置
        self.assertTrue(manager._config["performance_monitoring"]["enabled"])

    def test_cache_management_enabled(self):
        """测试启用缓存管理"""
        config = self.test_config.copy()
        config["cache_management"]["auto_cleanup"] = True

        manager = VisualizationManager(config=config)

        # 验证缓存管理配置
        self.assertTrue(manager._config["cache_management"]["auto_cleanup"])


class TestVisualizationManagerIntegration(BaseTestCase):
    """可视化管理器集成测试"""

    def setup_method(self, method=None) -> None:
        """测试前设置"""
        super().setup_method(method)

        self.test_config = {
            "service_config": {
                "theme": {"primary_color": "#1f77b4"},
                "charts": {"default_width": 800},
                "cache": {"enabled": True, "ttl": 300},
            },
            "performance_monitoring": {"enabled": True},
            "health_check": {"enabled": True},
            "cache_management": {"auto_cleanup": True},
        }

    def test_manager_service_integration(self):
        """测试管理器与服务的集成"""
        manager = VisualizationManager(config=self.test_config)

        # 验证管理器初始化
        self.assertTrue(manager.is_initialized)

        # 获取可视化服务
        service = manager.get_visualization_service()
        self.assertIsNotNone(service)

        # 测试服务功能
        status = manager.get_service_status()
        self.assertIsInstance(status, dict)
        self.assertIn("manager_name", status)

    def test_manager_lifecycle(self):
        """测试管理器生命周期"""
        # 创建管理器
        manager = VisualizationManager(config=self.test_config)

        # 验证初始状态
        self.assertTrue(manager.is_initialized)

        # 获取初始状态
        initial_status = manager.get_service_status()

        # 更新性能指标
        manager._update_performance_metrics()

        # 获取更新后状态
        updated_status = manager.get_service_status()

        # 验证状态变化
        self.assertGreater(
            updated_status["performance_metrics"]["last_update"],
            initial_status["performance_metrics"]["last_update"],
        )

    def test_manager_error_recovery(self):
        """测试管理器错误恢复"""
        manager = VisualizationManager(config=self.test_config)

        # 模拟服务故障
        manager._visualization_service = None

        # 获取状态应该显示服务不可用
        status = manager.get_service_status()
        self.assertEqual(status["service_status"], "not_available")

        # 尝试使用服务功能应该返回 None
        result = manager.render_evolution_chart({"data": "test"})
        self.assertIsNone(result)

    def test_manager_configuration_update(self):
        """测试管理器配置更新"""
        manager = VisualizationManager(config=self.test_config)

        # 验证初始配置
        self.assertTrue(manager._config["performance_monitoring"]["enabled"])

        # 更新配置
        new_config = self.test_config.copy()
        new_config["performance_monitoring"]["enabled"] = False

        # 创建新管理器实例
        new_manager = VisualizationManager(config=new_config)

        # 验证配置更新
        self.assertFalse(new_manager._config["performance_monitoring"]["enabled"])

    def test_get_status_logs_failure(self):
        """测试获取状态失败时记录错误日志"""
        manager = VisualizationManager(config=self.test_config)

        with patch.object(manager, "_validate_config", side_effect=TypeError("validate boom")):
            with patch.object(manager._logger, "error") as mock_error:
                status = manager.get_status()

        self.assertEqual(status, {"error": "validate boom"})
        mock_error.assert_called_once()
        args = mock_error.call_args[0]
        self.assertEqual(args[0], "获取状态失败: %s")
        self.assertEqual(str(args[1]), "validate boom")


if __name__ == "__main__":
    unittest.main(verbosity=2)
