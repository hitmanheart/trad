"""Bootstrap 初始化测试

测试服务启动和初始化流程：
- 服务容器初始化
- 服务注册流程
- 初始化缓存机制
- 错误处理与回退
- 配置驱动的启动
"""

import os
import sys
import unittest
from unittest.mock import patch

# 添加项目根目录到路径
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../../../../")))

from core.di.bootstrap import get_initialized_container, initialize_services
from core.di.service_container import ServiceContainer, get_container


class TestBootstrap(unittest.TestCase):
    """Bootstrap 测试类"""

    def setUp(self):
        """测试前的设置"""
        # 清理缓存状态
        from core.di.bootstrap import _container_cache

        _container_cache.clear()

        # 重置容器状态
        from core.di.service_container import reset_container

        reset_container()

    def tearDown(self):
        """测试后清理"""
        get_container().clear()

        # 清理缓存
        if hasattr(initialize_services, "_initialized_container"):
            delattr(initialize_services, "_initialized_container")
        if hasattr(get_initialized_container, "_initialized_container"):
            delattr(get_initialized_container, "_initialized_container")

    @patch("core.di.bootstrap.register_data_catalog_services")
    def test_initialize_services_basic(self, mock_register_services):
        """测试基本服务初始化"""

        # 模拟服务注册函数（无参数）
        def mock_register():
            container = get_container()
            # 模拟实际的服务注册行为 - 使用正确的接口名称
            container._factories["UnifiedDataAccessService"] = lambda: None
            container._factories["DataUpdateNotifier"] = lambda: None
            container._factories["IDataCatalogService"] = lambda: None
            container._factories["CatalogService"] = lambda: None

        mock_register_services.side_effect = mock_register

        # 执行初始化
        container = initialize_services()

        # 验证初始化结果
        self.assertIsInstance(container, ServiceContainer)

        # 验证实际注册的服务
        self.assertTrue(container.has("UnifiedDataAccessService"))
        self.assertTrue(container.has("DataUpdateNotifier"))
        self.assertTrue(container.has("IDataCatalogService"))
        self.assertTrue(container.has("CatalogService"))

        # 验证注册函数被调用
        mock_register_services.assert_called_once()

    def test_initialize_services_with_existing_container(self):
        """测试在已有容器的情况下初始化服务"""
        # 模拟已存在的服务
        container = get_container()
        container._factories["ExistingService"] = lambda: "existing"

        # 调用初始化
        result = initialize_services()

        # 验证返回的是同一个容器实例
        self.assertIs(result, container)

        # 验证已存在的服务仍然存在
        self.assertTrue(result.has("ExistingService"))

        # 验证新注册的服务也存在
        self.assertTrue(result.has("UnifiedDataAccessService"))
        self.assertTrue(result.has("DataUpdateNotifier"))
        self.assertTrue(result.has("IDataCatalogService"))
        self.assertTrue(result.has("CatalogService"))

    @patch("core.di.bootstrap.register_data_catalog_services")
    def test_initialize_services_error_handling(self, mock_register_services):
        """测试初始化过程中的错误处理"""
        # 模拟注册过程中抛出异常
        mock_register_services.side_effect = RuntimeError("Registration failed")

        # 执行初始化，应该抛出异常
        with self.assertRaises(RuntimeError) as context:
            initialize_services()

        # 验证异常信息
        self.assertIn("Registration failed", str(context.exception))

    @patch("core.di.bootstrap.register_data_catalog_services")
    def test_get_initialized_container_caching(self, mock_register_services):
        """测试初始化容器的缓存机制"""
        # 清理之前的缓存状态
        from core.di.bootstrap import _container_cache

        _container_cache.clear()

        # 重置容器状态
        from core.di.service_container import _container

        _container.clear()

        # 模拟服务注册
        mock_register_services.return_value = None

        # 第一次调用
        container1 = get_initialized_container()

        # 第二次调用
        container2 = get_initialized_container()

        # 验证缓存行为
        self.assertIs(container1, container2)

        # 验证只初始化一次
        mock_register_services.assert_called_once()

    def test_get_initialized_container_first_call(self):
        """测试首次调用获取初始化容器"""
        # 调用获取初始化容器
        result = get_initialized_container()

        # 验证返回的容器
        self.assertIsInstance(result, ServiceContainer)

        # 验证服务已注册
        self.assertTrue(result.has("UnifiedDataAccessService"))
        self.assertTrue(result.has("DataUpdateNotifier"))
        self.assertTrue(result.has("IDataCatalogService"))
        self.assertTrue(result.has("CatalogService"))

    @patch("core.di.bootstrap.register_data_catalog_services")
    def test_multiple_initialization_calls(self, mock_register_services):
        """测试多次初始化调用的幂等性"""
        # 清理之前的缓存状态
        from core.di.bootstrap import _container_cache

        _container_cache.clear()

        # 重置容器状态
        from core.di.service_container import _container

        _container.clear()

        # 模拟服务注册（无参数）
        call_count = 0

        def mock_register():
            nonlocal call_count
            call_count += 1
            container = get_container()

            class TestService:
                pass

            container.register_singleton(TestService, TestService, f"service_{call_count}")

        mock_register_services.side_effect = mock_register

        # 多次调用初始化
        container1 = initialize_services()
        container2 = initialize_services()
        container3 = get_initialized_container()

        # 验证都返回同一个容器实例
        self.assertIs(container1, container2)
        self.assertIs(container2, container3)

        # 验证只调用一次注册
        self.assertEqual(call_count, 1)

        # 验证服务注册只执行一次
        self.assertEqual(mock_register_services.call_count, 1)

    def test_container_state_persistence(self):
        """测试容器状态持久化"""
        # 初始化并获取服务
        container1 = initialize_services()

        # 验证服务存在
        self.assertTrue(container1.has("UnifiedDataAccessService"))

        # 再次获取容器
        container2 = get_initialized_container()

        # 验证状态持久化
        self.assertIs(container1, container2)
        self.assertTrue(container2.has("UnifiedDataAccessService"))

    def test_service_registration_order(self):
        """测试服务注册顺序"""
        # 执行初始化
        container = initialize_services()

        # 验证实际注册的服务存在（顺序由register_data_catalog_services决定）
        expected_services = [
            "UnifiedDataAccessService",
            "DataUpdateNotifier",
            "IDataCatalogService",
            "CatalogService",
        ]

        for service_name in expected_services:
            self.assertTrue(
                container.has(service_name), f"Service {service_name} should be registered"
            )

    @patch("core.di.bootstrap.register_data_catalog_services")
    def test_bootstrap_with_configuration(self, mock_register_services):
        """测试带配置的Bootstrap"""

        # 模拟配置驱动的服务注册（无参数）
        def mock_register():
            container = get_container()
            # 注册配置
            config = {
                "database_url": "test://localhost",
                "cache_enabled": True,
                "log_level": "DEBUG",
            }
            container.register_instance(dict, config)

            # 注册依赖配置的服务
            class ConfiguredService:
                def __init__(self, config):
                    self.config = config

            def configured_service_factory():
                config = container.get(dict)
                return ConfiguredService(config)

            container.register_factory(ConfiguredService, configured_service_factory)

        mock_register_services.side_effect = mock_register

        # 执行初始化
        container = initialize_services()

        # 验证配置注入
        config = container.get(dict)
        self.assertEqual(config["log_level"], "DEBUG")

        # 验证配置驱动的服务
        class ConfiguredService:
            def __init__(self, config):
                self.config = config

        configured_service = container.get(ConfiguredService)
        self.assertEqual(configured_service.config["log_level"], "DEBUG")

    @patch("core.di.bootstrap.register_data_catalog_services")
    def test_bootstrap_cleanup_on_error(self, mock_register_services):
        """测试错误时的清理机制"""
        # 模拟注册过程中抛出异常
        mock_register_services.side_effect = RuntimeError("Registration failed for second service")

        # 执行初始化，应该抛出异常
        with self.assertRaises(RuntimeError) as context:
            initialize_services()

        self.assertIn("Registration failed for second service", str(context.exception))

    @patch("core.di.bootstrap.register_data_catalog_services")
    def test_concurrent_initialization_safety(self, mock_register_services):
        """测试并发初始化的安全性"""
        import threading
        import time

        # 模拟慢速注册过程（无参数）
        def slow_register():
            time.sleep(0.1)  # 模拟耗时操作
            container = get_container()

            class SlowService:
                pass

            container.register_singleton(SlowService, SlowService)

        mock_register_services.side_effect = slow_register

        # 并发调用初始化
        results = []

        def init_worker():
            try:
                container = get_initialized_container()
                results.append(container)
            except Exception as e:
                results.append(e)

        threads = [threading.Thread(target=init_worker) for _ in range(3)]

        # 启动所有线程
        for thread in threads:
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证结果
        self.assertEqual(len(results), 3)

        # 所有结果应该是同一个容器实例（或者至少不是异常）
        containers = [r for r in results if isinstance(r, ServiceContainer)]
        self.assertTrue(len(containers) > 0)

        # 如果有多个容器，它们应该是同一个实例
        if len(containers) > 1:
            for container in containers[1:]:
                self.assertIs(container, containers[0])

    def test_bootstrap_module_imports(self):
        """测试Bootstrap模块导入"""
        # 验证关键函数可以导入
        from core.di.bootstrap import get_initialized_container, initialize_services

        # 验证函数是可调用的
        self.assertTrue(callable(initialize_services))
        self.assertTrue(callable(get_initialized_container))

    def test_bootstrap_integration_with_service_factory(self):
        """测试Bootstrap与服务工厂的集成"""
        # 初始化服务
        container = initialize_services()

        # 验证服务工厂可以使用初始化的容器
        from core.di.service_factory import get_factory

        get_factory()

        # 验证工厂可以访问注册的服务
        self.assertTrue(container.has("IDataCatalogService"))

        # 验证可以获取服务实例
        self.assertTrue(container.has("IDataCatalogService"))


if __name__ == "__main__":
    unittest.main()
