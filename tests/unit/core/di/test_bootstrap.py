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
        """测试前准备"""
        # 清理全局状态
        get_container().clear()

        # 重置初始化缓存（如果存在）
        if hasattr(initialize_services, "_initialized_container"):
            delattr(initialize_services, "_initialized_container")
        if hasattr(get_initialized_container, "_initialized_container"):
            delattr(get_initialized_container, "_initialized_container")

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

        # 模拟服务注册函数
        def mock_register(container):
            container.register_singleton("test_service", lambda c: "test_instance")

        mock_register_services.side_effect = mock_register

        # 执行初始化
        container = initialize_services()

        # 验证初始化结果
        self.assertIsInstance(container, ServiceContainer)
        self.assertTrue(container.has("test_service"))
        self.assertEqual(container.get("test_service"), "test_instance")

        # 验证注册函数被调用
        mock_register_services.assert_called_once_with(container)

    @patch("core.di.bootstrap.register_data_catalog_services")
    def test_initialize_services_with_existing_container(self, mock_register_services):
        """测试使用现有容器初始化"""
        # 预先在全局容器中注册服务
        existing_container = get_container()
        existing_container.register_singleton("existing_service", lambda c: "existing_instance")

        # 模拟服务注册
        def mock_register(container):
            container.register_singleton("new_service", lambda c: "new_instance")

        mock_register_services.side_effect = mock_register

        # 执行初始化
        container = initialize_services()

        # 验证容器是同一个实例
        self.assertIs(container, existing_container)

        # 验证现有服务保持不变
        self.assertTrue(container.has("existing_service"))
        self.assertEqual(container.get("existing_service"), "existing_instance")

        # 验证新服务被添加
        self.assertTrue(container.has("new_service"))
        self.assertEqual(container.get("new_service"), "new_instance")

    @patch("core.di.bootstrap.register_data_catalog_services")
    def test_initialize_services_error_handling(self, mock_register_services):
        """测试初始化过程中的错误处理"""
        # 模拟注册过程中抛出异常
        mock_register_services.side_effect = Exception("Registration failed")

        # 执行初始化，应该处理异常
        with self.assertRaises(RuntimeError):
            initialize_services()

    @patch("core.di.bootstrap.register_data_catalog_services")
    def test_get_initialized_container_caching(self, mock_register_services):
        """测试初始化容器的缓存机制"""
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

    @patch("core.di.bootstrap.register_data_catalog_services")
    def test_get_initialized_container_first_call(self, mock_register_services):
        """测试首次调用初始化容器"""

        # 模拟服务注册
        def mock_register(container):
            container.register_singleton("bootstrap_service", lambda c: "bootstrap_instance")

        mock_register_services.side_effect = mock_register

        # 首次调用
        container = get_initialized_container()

        # 验证初始化结果
        self.assertIsInstance(container, ServiceContainer)
        self.assertTrue(container.has("bootstrap_service"))
        self.assertEqual(container.get("bootstrap_service"), "bootstrap_instance")

    @patch("core.di.bootstrap.register_data_catalog_services")
    def test_multiple_initialization_calls(self, mock_register_services):
        """测试多次初始化调用的幂等性"""
        # 模拟服务注册
        call_count = 0

        def mock_register(container):
            nonlocal call_count
            call_count += 1
            container.register_singleton(
                f"service_{call_count}", lambda c: f"instance_{call_count}"
            )

        mock_register_services.side_effect = mock_register

        # 多次调用初始化
        container1 = initialize_services()
        container2 = initialize_services()
        container3 = get_initialized_container()

        # 验证都返回同一个容器实例
        self.assertIs(container1, container2)
        self.assertIs(container2, container3)

        # 验证服务注册只执行一次
        self.assertEqual(mock_register_services.call_count, 1)
        self.assertEqual(call_count, 1)

    @patch("core.di.bootstrap.register_data_catalog_services")
    def test_container_state_persistence(self, mock_register_services):
        """测试容器状态持久化"""

        # 模拟服务注册
        def mock_register(container):
            container.register_singleton("persistent_service", lambda c: "persistent_instance")

        mock_register_services.side_effect = mock_register

        # 初始化并获取服务
        container1 = initialize_services()
        service1 = container1.get("persistent_service")

        # 再次获取容器和服务
        container2 = get_initialized_container()
        service2 = container2.get("persistent_service")

        # 验证状态持久化
        self.assertIs(container1, container2)
        self.assertIs(service1, service2)  # 单例服务应该是同一个实例

    @patch("core.di.bootstrap.register_data_catalog_services")
    def test_service_registration_order(self, mock_register_services):
        """测试服务注册顺序"""
        registration_order = []

        def mock_register(container):
            # 模拟按特定顺序注册服务
            services = [
                ("config_service", "config_instance"),
                ("data_service", "data_instance"),
                ("analysis_service", "analysis_instance"),
            ]

            for name, instance in services:
                registration_order.append(name)
                container.register_singleton(name, lambda c, inst=instance: inst)

        mock_register_services.side_effect = mock_register

        # 执行初始化
        container = initialize_services()

        # 验证注册顺序
        expected_order = ["config_service", "data_service", "analysis_service"]
        self.assertEqual(registration_order, expected_order)

        # 验证所有服务都已注册
        for service_name in expected_order:
            self.assertTrue(container.has(service_name))

    @patch("core.di.bootstrap.register_data_catalog_services")
    def test_bootstrap_with_configuration(self, mock_register_services):
        """测试带配置的Bootstrap"""

        # 模拟配置驱动的服务注册
        def mock_register(container):
            # 注册配置
            config = {
                "database_url": "test://localhost",
                "cache_enabled": True,
                "log_level": "DEBUG",
            }
            container.register_instance("config", config)

            # 注册依赖配置的服务
            container.register_singleton(
                "configured_service", lambda c: f"service_with_{c.get('config')['log_level']}"
            )

        mock_register_services.side_effect = mock_register

        # 执行初始化
        container = initialize_services()

        # 验证配置注入
        config = container.get("config")
        self.assertEqual(config["log_level"], "DEBUG")

        # 验证配置驱动的服务
        configured_service = container.get("configured_service")
        self.assertEqual(configured_service, "service_with_DEBUG")

    @patch("core.di.bootstrap.register_data_catalog_services")
    def test_bootstrap_cleanup_on_error(self, mock_register_services):
        """测试错误时的清理机制"""

        # 模拟部分成功的注册过程
        def mock_register(container):
            # 成功注册第一个服务
            container.register_singleton("success_service", lambda c: "success")

            # 第二个服务注册失败
            raise Exception("Registration failed for second service")

        mock_register_services.side_effect = mock_register

        # 执行初始化，应该抛出异常
        with self.assertRaises(Exception) as context:
            initialize_services()

        self.assertIn("Registration failed", str(context.exception))

        # 验证容器状态（根据实现可能需要清理或保持部分状态）
        # 这里的行为取决于具体的错误处理策略

    @patch("core.di.bootstrap.register_data_catalog_services")
    def test_concurrent_initialization_safety(self, mock_register_services):
        """测试并发初始化的安全性"""
        import threading
        import time

        # 模拟慢速注册过程
        def slow_register(container):
            time.sleep(0.1)  # 模拟耗时操作
            container.register_singleton("slow_service", lambda c: "slow_instance")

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

    @patch("core.di.bootstrap.register_data_catalog_services")
    def test_bootstrap_integration_with_service_factory(self, mock_register_services):
        """测试Bootstrap与服务工厂的集成"""

        # 模拟注册数据目录服务
        def mock_register(container):
            container.register_singleton("IDataCatalogService", lambda c: "mock_catalog_service")

        mock_register_services.side_effect = mock_register

        # 初始化服务

        # 验证服务工厂可以使用初始化的容器
        from core.di.service_factory import get_factory

        factory = get_factory()

        # 验证工厂可以访问注册的服务
        catalog_service = factory.get_data_catalog_service()
        self.assertEqual(catalog_service, "mock_catalog_service")


if __name__ == "__main__":
    unittest.main()
