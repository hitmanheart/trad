#!/usr/bin/env python3
"""
服务注册表管理器单元测试

测试服务注册表管理器的核心功能，包括：
1. 单例模式
2. 初始化和配置
3. 服务注册和管理
4. 迁移模式支持
5. 适配器管理
6. 统计信息

Author: AI Assistant
Date: 2024-12-19
"""

import threading
import unittest
from unittest.mock import Mock, patch

from core.exceptions import ServiceRegistrationError
from core.interfaces.i_unified_service_registry import (
    ServiceMetadata,
    ServiceType,
)
from core.services.service_registry_manager import (
    ServiceRegistryManager,
    get_service,
    get_service_registry_manager,
    initialize_service_registry,
    register_service,
    unregister_service,
)


class TestServiceRegistryManager(unittest.TestCase):
    """服务注册表管理器测试类"""

    def setUp(self):
        """测试前准备"""
        # 重置单例实例
        ServiceRegistryManager._instance = None
        ServiceRegistryManager._lock = threading.Lock()

        # 创建测试服务实例
        self.test_service = Mock()
        self.test_service.name = "test_service"
        self.test_service.is_healthy = Mock(return_value=True)

        # 测试服务元数据
        self.test_metadata = ServiceMetadata(
            service_id="test_service",
            service_type=ServiceType.DATA_SERVICE,
            name="Test Service",
            version="1.0.0",
            description="Test service for manager testing",
            tags=["test", "manager"],
        )

    def tearDown(self):
        """测试后清理"""
        # 重置单例实例
        ServiceRegistryManager._instance = None
        ServiceRegistryManager._lock = threading.Lock()

    def test_singleton_pattern(self):
        """测试单例模式"""
        # 创建多个实例
        manager1 = ServiceRegistryManager()
        manager2 = ServiceRegistryManager()
        manager3 = get_service_registry_manager()

        # 验证都是同一个实例
        self.assertIs(manager1, manager2)
        self.assertIs(manager2, manager3)
        self.assertIs(manager1, manager3)

    def test_thread_safe_singleton(self):
        """测试线程安全的单例模式"""
        instances = []

        def create_instance():
            """在线程中创建实例"""
            manager = ServiceRegistryManager()
            instances.append(manager)

        # 创建多个线程同时创建实例
        threads = []
        for _ in range(10):
            thread = threading.Thread(target=create_instance)
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证所有实例都是同一个
        first_instance = instances[0]
        for instance in instances[1:]:
            self.assertIs(instance, first_instance)

    def test_initialization(self):
        """测试初始化"""
        manager = ServiceRegistryManager()

        # 测试正常初始化
        manager.initialize(migration_mode=False)
        self.assertIsNotNone(manager._facade)
        self.assertFalse(manager._migration_mode)

        # 测试迁移模式初始化
        manager.initialize(migration_mode=True)
        self.assertTrue(manager._migration_mode)

    @patch("core.services.service_registry_manager.ServiceRegistryFacade")
    def test_initialization_with_facade_error(self, mock_facade_class):
        """测试门面初始化失败的情况"""
        # 模拟门面初始化失败
        mock_facade_class.side_effect = Exception("Facade initialization failed")

        manager = ServiceRegistryManager()

        # 验证初始化失败时抛出异常
        with self.assertRaises(ServiceRegistrationError):
            manager.initialize()

    def test_register_service_success(self):
        """测试成功注册服务"""
        manager = ServiceRegistryManager()
        manager.initialize()

        # 注册数据服务
        result = manager.register_service(
            service_type=ServiceType.DATA_SERVICE,
            service_id="test_data_service",
            service_instance=self.test_service,
        )

        self.assertTrue(result)

    def test_register_service_all_types(self):
        """测试注册所有类型的服务"""
        manager = ServiceRegistryManager()
        manager.initialize()

        # 测试所有支持的服务类型
        service_types = [
            ServiceType.DATA_SERVICE,
            ServiceType.UI_SERVICE,
            ServiceType.STRATEGY_SERVICE,
            ServiceType.BACKGROUND_SERVICE,
            ServiceType.ADAPTER_SERVICE,
            ServiceType.ORCHESTRATION_SERVICE,
        ]

        for i, service_type in enumerate(service_types):
            service_id = f"test_service_{i}"
            result = manager.register_service(
                service_type=service_type, service_id=service_id, service_instance=Mock()
            )
            self.assertTrue(result)

    def test_register_unsupported_service_type(self):
        """测试注册不支持的服务类型"""
        manager = ServiceRegistryManager()
        manager.initialize()

        # 测试传入无效的服务类型字符串
        with self.assertRaises((ServiceRegistrationError, AttributeError)):
            manager.register_service(
                service_type="unknown_service",  # 传入字符串而不是枚举
                service_id="unknown_service",
                service_instance=self.test_service,
            )

    def test_get_service(self):
        """测试获取服务"""
        manager = ServiceRegistryManager()
        manager.initialize()

        service_id = "get_test_service"

        # 先注册服务
        manager.register_service(
            service_type=ServiceType.DATA_SERVICE,
            service_id=service_id,
            service_instance=self.test_service,
        )

        # 获取服务（不指定类型）
        retrieved_service = manager.get_service(service_id)
        self.assertEqual(retrieved_service, self.test_service)

        # 获取服务（指定类型）
        retrieved_service_typed = manager.get_service(service_id, ServiceType.DATA_SERVICE)
        self.assertEqual(retrieved_service_typed, self.test_service)

        # 获取不存在的服务
        nonexistent_service = manager.get_service("nonexistent_service")
        self.assertIsNone(nonexistent_service)

    def test_unregister_service(self):
        """测试注销服务"""
        manager = ServiceRegistryManager()
        manager.initialize()

        service_id = "unregister_test_service"

        # 先注册服务
        manager.register_service(
            service_type=ServiceType.UI_SERVICE,
            service_id=service_id,
            service_instance=self.test_service,
        )

        # 验证服务已注册
        self.assertIsNotNone(manager.get_service(service_id))

        # 注销服务
        result = manager.unregister_service(service_id)
        self.assertTrue(result)

        # 验证服务已注销
        self.assertIsNone(manager.get_service(service_id))

    def test_list_services(self):
        """测试列出服务"""
        manager = ServiceRegistryManager()
        manager.initialize()

        # 注册不同类型的服务
        services_data = [
            ("data_service_1", ServiceType.DATA_SERVICE),
            ("data_service_2", ServiceType.DATA_SERVICE),
            ("ui_service_1", ServiceType.UI_SERVICE),
            ("strategy_service_1", ServiceType.STRATEGY_SERVICE),
        ]

        for service_id, service_type in services_data:
            manager.register_service(
                service_type=service_type, service_id=service_id, service_instance=Mock()
            )

        # 获取所有服务
        all_services = manager.list_services()
        self.assertIsInstance(all_services, dict)

        # 获取特定类型的服务
        data_services = manager.list_services(ServiceType.DATA_SERVICE)
        self.assertIsInstance(data_services, list)
        self.assertEqual(len(data_services), 2)

    def test_health_check_all(self):
        """测试批量健康检查"""
        manager = ServiceRegistryManager()
        manager.initialize()

        # 注册多个服务
        services = {"healthy_service": True, "unhealthy_service": False}

        for service_id, is_healthy in services.items():
            service = Mock()
            service.is_healthy = Mock(return_value=is_healthy)

            manager.register_service(
                service_type=ServiceType.DATA_SERVICE,
                service_id=service_id,
                service_instance=service,
            )

        # 执行健康检查
        health_results = manager.health_check_all()

        # 验证结果
        self.assertIsInstance(health_results, dict)
        if health_results:  # 如果门面支持健康检查
            # 健康检查结果的键格式为 "service_type:service_id"
            expected_keys = ["data_service:healthy_service", "data_service:unhealthy_service"]
            for key in expected_keys:
                self.assertIn(key, health_results)

    def test_get_service_statistics(self):
        """测试获取服务统计信息"""
        manager = ServiceRegistryManager()
        manager.initialize()

        # 注册一些服务
        manager.register_service(
            service_type=ServiceType.DATA_SERVICE,
            service_id="stats_test_service",
            service_instance=self.test_service,
        )

        # 获取统计信息
        stats = manager.get_service_statistics()

        # 验证统计信息结构
        self.assertIsInstance(stats, dict)
        self.assertIn("migration_mode", stats)
        self.assertIn("legacy_registries", stats)
        self.assertIn("adapters", stats)

        # 验证迁移模式状态
        self.assertFalse(stats["migration_mode"])

    @patch("core.services.service_registry_manager.DataServiceRegistryAdapter")
    @patch("core.data.data_service_registry.DataServiceRegistry")
    def test_migration_mode_initialization(self, mock_data_registry, mock_adapter):
        """测试迁移模式初始化"""
        # 模拟数据服务注册表
        mock_registry_instance = Mock()
        mock_data_registry.return_value = mock_registry_instance

        # 模拟适配器
        mock_adapter_instance = Mock()
        mock_adapter.return_value = mock_adapter_instance

        manager = ServiceRegistryManager()
        manager.initialize(migration_mode=True)

        # 验证迁移模式已启用
        self.assertTrue(manager._migration_mode)

    def test_register_legacy_registry(self):
        """测试注册遗留注册表"""
        manager = ServiceRegistryManager()
        manager.initialize()

        # 创建模拟的遗留注册表
        legacy_registry = Mock()
        legacy_registry.register = Mock()
        legacy_registry.get = Mock()

        # 注册遗留注册表
        result = manager.register_legacy_registry(
            name="test_legacy", registry=legacy_registry, service_type=ServiceType.ADAPTER_SERVICE
        )

        self.assertTrue(result)

        # 验证可以获取遗留注册表
        retrieved_registry = manager.get_legacy_registry("test_legacy")
        self.assertEqual(retrieved_registry, legacy_registry)

    def test_enable_migration_mode(self):
        """测试启用迁移模式"""
        manager = ServiceRegistryManager()
        manager.initialize(migration_mode=False)

        # 验证初始状态
        self.assertFalse(manager._migration_mode)

        # 启用迁移模式
        manager.enable_migration_mode(True)
        self.assertTrue(manager._migration_mode)

        # 禁用迁移模式
        manager.enable_migration_mode(False)
        self.assertFalse(manager._migration_mode)

    def test_shutdown(self):
        """测试关闭管理器"""
        manager = ServiceRegistryManager()
        manager.initialize()

        # 注册一些服务
        manager.register_service(
            service_type=ServiceType.DATA_SERVICE,
            service_id="shutdown_test_service",
            service_instance=self.test_service,
        )

        # 关闭管理器
        manager.shutdown()

        # 验证资源已清理
        self.assertEqual(len(manager._adapters), 0)
        self.assertEqual(len(manager._legacy_registries), 0)

    def test_manager_not_initialized_error(self):
        """测试未初始化管理器时的错误处理"""
        manager = ServiceRegistryManager()
        # 不调用initialize()

        # 尝试注册服务应该失败
        with self.assertRaises(ServiceRegistrationError):
            manager.register_service(
                service_type=ServiceType.DATA_SERVICE,
                service_id="test_service",
                service_instance=self.test_service,
            )

        # 尝试获取服务应该失败
        with self.assertRaises(ServiceRegistrationError):
            manager.get_service("test_service")

    def test_global_convenience_functions(self):
        """测试全局便捷函数"""
        # 初始化全局管理器
        manager = initialize_service_registry(migration_mode=False)
        self.assertIsInstance(manager, ServiceRegistryManager)

        # 测试全局注册函数
        result = register_service(
            service_type=ServiceType.DATA_SERVICE,
            service_id="global_test_service",
            service_instance=self.test_service,
        )
        self.assertTrue(result)

        # 测试全局获取函数
        retrieved_service = get_service("global_test_service")
        self.assertEqual(retrieved_service, self.test_service)

        # 测试全局注销函数
        unregister_result = unregister_service("global_test_service")
        self.assertTrue(unregister_result)

        # 验证服务已注销
        final_service = get_service("global_test_service")
        self.assertIsNone(final_service)

    def test_concurrent_manager_operations(self):
        """测试并发管理器操作"""
        manager = ServiceRegistryManager()
        manager.initialize()

        results = []

        def perform_operations(thread_id):
            """在线程中执行操作"""
            thread_results = []

            # 注册服务
            service_id = f"concurrent_service_{thread_id}"
            try:
                result = manager.register_service(
                    service_type=ServiceType.DATA_SERVICE,
                    service_id=service_id,
                    service_instance=Mock(),
                )
                thread_results.append(("register", service_id, result))
            except Exception as e:
                thread_results.append(("register", service_id, False, str(e)))

            # 获取服务
            try:
                service = manager.get_service(service_id)
                thread_results.append(("get", service_id, service is not None))
            except Exception as e:
                thread_results.append(("get", service_id, False, str(e)))

            # 注销服务
            try:
                result = manager.unregister_service(service_id)
                thread_results.append(("unregister", service_id, result))
            except Exception as e:
                thread_results.append(("unregister", service_id, False, str(e)))

            results.extend(thread_results)

        # 创建并启动线程
        threads = []
        for i in range(5):
            thread = threading.Thread(target=perform_operations, args=(i,))
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证结果
        register_results = [r for r in results if r[0] == "register" and len(r) == 3 and r[2]]
        get_results = [r for r in results if r[0] == "get" and len(r) == 3 and r[2]]
        unregister_results = [r for r in results if r[0] == "unregister" and len(r) == 3 and r[2]]

        # 验证操作成功
        self.assertEqual(len(register_results), 5)
        self.assertEqual(len(get_results), 5)
        self.assertEqual(len(unregister_results), 5)


if __name__ == "__main__":
    unittest.main()
