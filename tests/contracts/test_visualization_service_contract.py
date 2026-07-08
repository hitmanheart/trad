"""
可视化服务契约测试
验证可视化服务接口的契约一致性，确保接口签名、字段类型和行为符合预期。
"""

from __future__ import annotations

import inspect
import unittest

from tests.base.base_test_case import BaseTestCase
from zservices.visualization.visualization_manager import VisualizationManager
from zservices.visualization.visualization_manager_factory import (
    VisualizationManagerFactory,
    get_visualization_manager_factory,
    reset_visualization_manager_factory_for_tests,
)
from zservices.visualization.visualization_service import VisualizationService
from zservices.visualization.visualization_service_factory import (
    VisualizationServiceFactory,
    get_visualization_service_factory,
    reset_visualization_service_factory_for_tests,
)


class TestVisualizationServiceContract(BaseTestCase):
    """可视化服务契约测试"""

    def setup_method(self, method: object | None = None) -> None:
        """测试前设置"""
        super().setup_method(method)

        reset_visualization_service_factory_for_tests()

    def test_service_class_exists(self) -> None:
        """测试服务类存在"""
        # 验证类存在
        self.assertTrue(hasattr(VisualizationService, "__init__"))
        self.assertTrue(inspect.isclass(VisualizationService))

    def test_service_initialization_signature(self) -> None:
        """测试服务初始化方法签名"""
        # 获取初始化方法签名
        init_signature = inspect.signature(VisualizationService.__init__)

        # 验证参数
        params = list(init_signature.parameters.keys())
        self.assertIn("self", params)
        self.assertIn("config", params)
        self.assertIn("config_manager", params)

        # 验证参数默认值
        config_param = init_signature.parameters["config"]
        config_manager_param = init_signature.parameters["config_manager"]

        self.assertEqual(config_param.default, None)
        self.assertEqual(config_manager_param.default, None)

    def test_service_required_methods_exist(self) -> None:
        """测试服务必需方法存在"""
        required_methods = [
            "render_evolution_chart",
            "render_system_dashboard",
            "export_chart",
            "clear_cache",
            "get_service_status",
            "health_check",
        ]

        for method_name in required_methods:
            self.assertTrue(
                hasattr(VisualizationService, method_name), f"方法 {method_name} 不存在"
            )
            self.assertTrue(
                callable(getattr(VisualizationService, method_name)), f"方法 {method_name} 不可调用"
            )

    def test_render_evolution_chart_signature(self) -> None:
        """测试渲染进化图表方法签名"""
        method = VisualizationService.render_evolution_chart
        signature = inspect.signature(method)

        # 验证参数
        params = list(signature.parameters.keys())
        self.assertIn("self", params)
        self.assertIn("evolution_data", params)

        # 验证参数类型注解
        evolution_data_param = signature.parameters["evolution_data"]
        self.assertIsNotNone(evolution_data_param.annotation)

    def test_render_system_dashboard_signature(self) -> None:
        """测试渲染系统仪表板方法签名"""
        method = VisualizationService.render_system_dashboard
        signature = inspect.signature(method)

        # 验证参数
        params = list(signature.parameters.keys())
        self.assertIn("self", params)
        self.assertIn("system_metrics", params)

    def test_export_chart_signature(self) -> None:
        """测试导出图表方法签名"""
        method = VisualizationService.export_chart
        signature = inspect.signature(method)

        # 验证参数
        params = list(signature.parameters.keys())
        self.assertIn("self", params)
        self.assertIn("chart_data", params)
        self.assertIn("file_path", params)

    def test_service_properties_exist(self) -> None:
        """测试服务属性存在"""
        service = VisualizationService()

        # 验证必需属性
        required_properties = ["is_initialized", "service_name"]

        for prop_name in required_properties:
            self.assertTrue(hasattr(service, prop_name), f"属性{prop_name} 不存在")

    def test_service_initialization_contract(self) -> None:
        """测试服务初始化契约"""
        # 测试默认初始化
        service = VisualizationService()
        self.assertTrue(service.is_initialized)
        self.assertEqual(service.service_name, "visualization_service")

        # 测试带配置初始化
        config = {"theme": {"primary_color": "#1f77b4"}}
        service_with_config = VisualizationService(config=config)
        self.assertTrue(service_with_config.is_initialized)

    def test_service_method_return_types(self) -> None:
        """测试服务方法返回类型"""
        service = VisualizationService()

        # 测试 get_service_status 返回类型
        status = service.get_service_status()
        self.assertIsInstance(status, dict)
        self.assertIn("service_name", status)
        self.assertIn("status", status)

        # 测试 health_check 返回类型
        health = service.health_check()
        self.assertIsInstance(health, dict)
        self.assertIn("healthy", health)

        # 测试 clear_cache 返回类型
        result = service.clear_cache()
        self.assertIsInstance(result, bool)

    def test_service_error_handling_contract(self) -> None:
        """测试服务错误处理契约"""
        service = VisualizationService()

        # 测试无效输入处理
        result = service.render_evolution_chart(None)
        self.assertIsNone(result)

        service.render_system_dashboard(None)

        result = service.export_chart(None, "png")
        self.assertFalse(result)


class TestVisualizationServiceFactoryContract(BaseTestCase):
    """可视化服务工厂契约测试"""

    def setup_method(self, method: object | None = None) -> None:
        """测试前设置"""
        super().setup_method(method)

        reset_visualization_service_factory_for_tests()

    def test_factory_class_exists(self) -> None:
        """测试工厂类存在"""
        self.assertTrue(inspect.isclass(VisualizationServiceFactory))

    def test_factory_default_getter_contract(self) -> None:
        """测试模块默认工厂入口契约"""
        factory1 = get_visualization_service_factory()
        factory2 = get_visualization_service_factory()
        self.assertIs(factory1, factory2)
        self.assertIsNot(VisualizationServiceFactory(), VisualizationServiceFactory())

    def test_factory_create_method_signature(self) -> None:
        """测试工厂创建方法签名"""
        factory = get_visualization_service_factory()

        # 验证服务创建方法存在
        self.assertTrue(hasattr(factory, "get_or_create_service"))

        # 获取方法签名
        method = factory.get_or_create_service
        signature = inspect.signature(method)

        # 验证参数
        params = list(signature.parameters.keys())
        self.assertIn("config", params)
        self.assertIn("config_manager", params)

    def test_factory_configuration_methods(self) -> None:
        """测试工厂配置方法"""
        factory = get_visualization_service_factory()

        # 验证配置相关方法存在
        config_methods = ["get_service_config", "validate_service_config", "reset_service"]

        for method_name in config_methods:
            self.assertTrue(hasattr(factory, method_name), f"方法 {method_name} 不存在")

    def test_factory_service_creation_contract(self) -> None:
        """测试工厂服务创建契约"""
        factory = get_visualization_service_factory()

        # 创建服务实例
        service = factory.get_or_create_service()

        # 验证返回的是正确类型
        assert isinstance(service, VisualizationService)
        self.assertIsInstance(service, VisualizationService)
        self.assertTrue(service.is_initialized)


class TestVisualizationManagerContract(BaseTestCase):
    """可视化管理器契约测试"""

    def setup_method(self, method: object | None = None) -> None:
        """测试前设置"""
        super().setup_method(method)

    def test_manager_class_exists(self) -> None:
        """测试管理器类存在"""
        self.assertTrue(inspect.isclass(VisualizationManager))

    def test_manager_initialization_signature(self) -> None:
        """测试管理器初始化方法签名"""
        init_signature = inspect.signature(VisualizationManager.__init__)

        # 验证参数
        params = list(init_signature.parameters.keys())
        self.assertIn("self", params)
        self.assertIn("config", params)
        self.assertIn("config_manager", params)

    def test_manager_required_methods_exist(self) -> None:
        """测试管理器必需方法存在"""
        required_methods = [
            "get_visualization_service",
            "render_evolution_chart",
            "render_system_dashboard",
            "export_chart",
            "clear_cache",
            "get_service_status",
        ]

        for method_name in required_methods:
            self.assertTrue(
                hasattr(VisualizationManager, method_name), f"方法 {method_name} 不存在"
            )

    def test_manager_service_integration_contract(self) -> None:
        """测试管理器服务集成契约"""
        manager = VisualizationManager()

        # 验证管理器初始化
        self.assertTrue(manager.is_initialized)
        self.assertEqual(manager.manager_name, "visualization_manager")

        # 验证服务获取
        service = manager.get_visualization_service()
        if service is not None:
            self.assertIsInstance(service, VisualizationService)

    def test_manager_delegation_contract(self) -> None:
        """测试管理器委托契约"""
        manager = VisualizationManager()

        # 测试方法委托行为
        status = manager.get_service_status()
        self.assertIsInstance(status, dict)
        self.assertIn("manager_name", status)

        # 测试缓存清理委托
        result = manager.clear_cache()
        self.assertIsInstance(result, bool)


class TestVisualizationManagerFactoryContract(BaseTestCase):
    """可视化管理器工厂契约测试"""

    def setup_method(self, method: object | None = None) -> None:
        """测试前设置"""
        super().setup_method(method)

        reset_visualization_manager_factory_for_tests()

    def test_manager_factory_class_exists(self) -> None:
        """测试管理器工厂类存在"""
        self.assertTrue(inspect.isclass(VisualizationManagerFactory))

    def test_manager_factory_singleton_contract(self) -> None:
        """测试管理器默认工厂入口契约"""
        factory1 = get_visualization_manager_factory()
        factory2 = get_visualization_manager_factory()
        self.assertIs(factory1, factory2)
        self.assertIsNot(VisualizationManagerFactory(), VisualizationManagerFactory())

    def test_manager_factory_configuration_methods(self) -> None:
        """测试管理器工厂配置方法"""
        factory = get_visualization_manager_factory()

        # 验证配置相关方法存在
        config_methods = ["get_manager_config", "validate_manager_config", "reset_manager"]

        for method_name in config_methods:
            self.assertTrue(hasattr(factory, method_name), f"方法 {method_name} 不存在")

    def test_manager_factory_creation_contract(self) -> None:
        """测试管理器工厂创建契约"""
        factory = get_visualization_manager_factory()

        # 创建管理器实例
        manager = factory.get_instance("default")

        # 验证返回的是正确类型
        assert isinstance(manager, VisualizationManager)
        self.assertIsInstance(manager, VisualizationManager)
        self.assertTrue(manager.is_initialized)


class TestVisualizationModuleContract(BaseTestCase):
    """可视化模块契约测试"""

    def test_module_exports_contract(self) -> None:
        """测试模块导出契约"""
        # 测试模块导入
        from zservices.visualization import (
            VisualizationManager,
            VisualizationManagerFactory,
            VisualizationService,
            VisualizationServiceFactory,
            get_visualization_manager,
            get_visualization_manager_factory,
            get_visualization_service,
            get_visualization_service_factory,
        )

        # 验证类存在
        self.assertTrue(inspect.isclass(VisualizationService))
        self.assertTrue(inspect.isclass(VisualizationServiceFactory))
        self.assertTrue(inspect.isclass(VisualizationManager))
        self.assertTrue(inspect.isclass(VisualizationManagerFactory))

        # 验证便捷函数存在
        self.assertTrue(callable(get_visualization_service))
        self.assertTrue(callable(get_visualization_service_factory))
        self.assertTrue(callable(get_visualization_manager))
        self.assertTrue(callable(get_visualization_manager_factory))

    def test_convenience_functions_contract(self) -> None:
        """测试便捷函数契约"""
        from zservices.visualization import (
            get_visualization_manager,
            get_visualization_manager_factory,
            get_visualization_service,
            get_visualization_service_factory,
        )

        # 测试服务便捷函数
        service = get_visualization_service()
        self.assertIsInstance(service, VisualizationService)

        # 测试服务工厂便捷函数
        service_factory = get_visualization_service_factory()
        self.assertIsInstance(service_factory, VisualizationServiceFactory)

        # 测试管理器便捷函数
        manager = get_visualization_manager()
        self.assertIsInstance(manager, VisualizationManager)

        # 测试管理器工厂便捷函数
        manager_factory = get_visualization_manager_factory()
        self.assertIsInstance(manager_factory, VisualizationManagerFactory)

    def test_integration_contract(self) -> None:
        """测试集成契约"""
        from zservices.visualization import get_visualization_manager, get_visualization_service

        # 获取管理器和服务
        manager = get_visualization_manager()
        service = get_visualization_service()

        # 验证集成工作
        self.assertTrue(manager.is_initialized)
        self.assertTrue(service.is_initialized)

        # 验证管理器可以获取服务
        managed_service = manager.get_visualization_service()
        if managed_service is not None:
            self.assertIsInstance(managed_service, VisualizationService)


class TestVisualizationConfigurationContract(BaseTestCase):
    """可视化配置契约测试"""

    def test_service_configuration_schema(self) -> None:
        """测试服务配置模式"""
        # 创建服务并获取默认配置（仅验证创建，不保存实例）
        VisualizationService()

        # 验证配置结构（通过工厂获取）
        from zservices.visualization import get_visualization_service_factory

        factory = get_visualization_service_factory()

        # 测试配置验证方法
        valid_config = {
            "theme": {"primary_color": "#1f77b4"},
            "charts": {"default_width": 800, "default_height": 600},
            "cache": {"enabled": True, "ttl": 300},
            "export": {"default_format": "png"},
        }

        is_valid = factory.validate_service_config(valid_config)
        self.assertTrue(is_valid)

    def test_manager_configuration_schema(self) -> None:
        """测试管理器配置模式"""
        # 获取管理器工厂并测试配置验证
        from zservices.visualization import get_visualization_manager_factory

        factory = get_visualization_manager_factory()

        valid_config = {
            "service_config": {"theme": {"primary_color": "#1f77b4"}},
            "performance_monitoring": {"enabled": True, "metrics_interval": 60},
            "health_check": {"enabled": True, "check_interval": 30},
            "cache_management": {"auto_cleanup": True, "cleanup_interval": 300},
        }

        is_valid = factory.validate_manager_config(valid_config)
        self.assertTrue(is_valid)


if __name__ == "__main__":
    unittest.main(verbosity=2)
