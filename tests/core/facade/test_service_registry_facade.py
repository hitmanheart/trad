#!/usr/bin/env python3
"""
服务注册表门面单元测试

测试服务注册表门面的核心功能，包括：
1. 多种服务类型的注册和管理
2. 缓存机制
3. 健康检查
4. 统计信息
5. 异常处理

Author: AI Assistant
Date: 2024-12-19
"""

import threading
import unittest
from unittest.mock import Mock

from core.exceptions import ServiceRegistrationError
from core.facade.service_registry_facade import ServiceRegistryFacade
from core.interfaces.i_unified_service_registry import (
    ServiceMetadata,
    ServiceType,
)


class TestServiceRegistryFacade(unittest.TestCase):
    """服务注册表门面测试类"""

    def setUp(self):
        """测试前准备"""
        self.facade = ServiceRegistryFacade()

        # 创建测试服务实例
        self.test_service = Mock()
        self.test_service.name = "test_service"
        self.test_service.is_healthy = Mock(return_value=True)

        # 测试服务元数据
        self.test_metadata = ServiceMetadata(
            name="Test Service",
            version="1.0.0",
            description="Test service for facade testing",
            tags=["test", "facade"],
            config={"timeout": 30},
        )

    def tearDown(self):
        """测试后清理"""
        self.facade.clear_cache()

    def test_register_data_service(self):
        """测试注册数据服务"""
        service_id = "test_data_service"

        # 注册数据服务
        result = self.facade.register_data_service(
            service_id=service_id, service_instance=self.test_service, metadata=self.test_metadata
        )

        # 验证注册结果
        self.assertTrue(result)

        # 验证服务可以获取
        retrieved_service = self.facade.get_service(service_id)
        self.assertEqual(retrieved_service, self.test_service)

        # 验证服务类型
        services_by_type = self.facade.get_service_by_type(ServiceType.DATA_SERVICE, service_id)
        self.assertEqual(services_by_type, self.test_service)

    def test_register_ui_service(self):
        """测试注册UI服务"""
        service_id = "test_ui_service"

        # 注册UI服务
        result = self.facade.register_ui_service(
            service_id=service_id, service_instance=self.test_service, metadata=self.test_metadata
        )

        # 验证注册结果
        self.assertTrue(result)

        # 验证服务可以获取
        retrieved_service = self.facade.get_service_by_type(ServiceType.UI_SERVICE, service_id)
        self.assertEqual(retrieved_service, self.test_service)

    def test_register_strategy_service(self):
        """测试注册策略服务"""
        service_id = "test_strategy_service"

        # 注册策略服务
        result = self.facade.register_strategy_service(
            service_id=service_id, service_instance=self.test_service, metadata=self.test_metadata
        )

        # 验证注册结果
        self.assertTrue(result)

        # 验证服务可以获取
        retrieved_service = self.facade.get_service_by_type(
            ServiceType.STRATEGY_SERVICE, service_id
        )
        self.assertEqual(retrieved_service, self.test_service)

    def test_register_background_service(self):
        """测试注册后台服务"""
        service_id = "test_background_service"

        # 注册后台服务
        result = self.facade.register_background_service(
            service_id=service_id, service_instance=self.test_service, metadata=self.test_metadata
        )

        # 验证注册结果
        self.assertTrue(result)

        # 验证服务可以获取
        retrieved_service = self.facade.get_service_by_type(
            ServiceType.BACKGROUND_SERVICE, service_id
        )
        self.assertEqual(retrieved_service, self.test_service)

    def test_register_adapter_service(self):
        """测试注册适配器服务"""
        service_id = "test_adapter_service"

        # 注册适配器服务
        result = self.facade.register_adapter_service(
            service_id=service_id, service_instance=self.test_service, metadata=self.test_metadata
        )

        # 验证注册结果
        self.assertTrue(result)

        # 验证服务可以获取
        retrieved_service = self.facade.get_service_by_type(ServiceType.ADAPTER_SERVICE, service_id)
        self.assertEqual(retrieved_service, self.test_service)

    def test_register_orchestration_service(self):
        """测试注册编排服务"""
        service_id = "test_orchestration_service"

        # 注册编排服务
        result = self.facade.register_orchestration_service(
            service_id=service_id, service_instance=self.test_service, metadata=self.test_metadata
        )

        # 验证注册结果
        self.assertTrue(result)

        # 验证服务可以获取
        retrieved_service = self.facade.get_service_by_type(
            ServiceType.ORCHESTRATION_SERVICE, service_id
        )
        self.assertEqual(retrieved_service, self.test_service)

    def test_unregister_service(self):
        """测试注销服务"""
        service_id = "service_to_unregister"

        # 先注册服务
        self.facade.register_data_service(
            service_id=service_id, service_instance=self.test_service, metadata=self.test_metadata
        )

        # 验证服务已注册
        self.assertIsNotNone(self.facade.get_service(service_id))

        # 注销服务
        result = self.facade.unregister_service(service_id)
        self.assertTrue(result)

        # 验证服务已注销
        self.assertIsNone(self.facade.get_service(service_id))

    def test_unregister_service_with_type(self):
        """测试按类型注销服务"""
        service_id = "typed_service_to_unregister"

        # 先注册服务
        self.facade.register_ui_service(
            service_id=service_id, service_instance=self.test_service, metadata=self.test_metadata
        )

        # 按类型注销服务
        result = self.facade.unregister_service(service_id, ServiceType.UI_SERVICE)
        self.assertTrue(result)

        # 验证服务已注销
        self.assertIsNone(self.facade.get_service_by_type(ServiceType.UI_SERVICE, service_id))

    def test_list_all_services(self):
        """测试列出所有服务"""
        # 注册不同类型的服务
        services_data = [
            ("data_service_1", ServiceType.DATA_SERVICE, self.facade.register_data_service),
            ("ui_service_1", ServiceType.UI_SERVICE, self.facade.register_ui_service),
            (
                "strategy_service_1",
                ServiceType.STRATEGY_SERVICE,
                self.facade.register_strategy_service,
            ),
        ]

        for service_id, _service_type, register_func in services_data:
            register_func(
                service_id=service_id, service_instance=Mock(), metadata=self.test_metadata
            )

        # 获取所有服务
        all_services = self.facade.list_all_services()

        # 验证服务数量
        total_services = sum(len(services) for services in all_services.values())
        self.assertEqual(total_services, 3)

        # 验证每种类型的服务数量
        self.assertEqual(len(all_services[ServiceType.DATA_SERVICE]), 1)
        self.assertEqual(len(all_services[ServiceType.UI_SERVICE]), 1)
        self.assertEqual(len(all_services[ServiceType.STRATEGY_SERVICE]), 1)

    def test_health_check_all(self):
        """测试批量健康检查"""
        # 注册多个服务，设置不同的健康状态
        services = {"healthy_service": True, "unhealthy_service": False}

        for service_id, is_healthy in services.items():
            service = Mock()
            service.is_healthy = Mock(return_value=is_healthy)

            self.facade.register_data_service(
                service_id=service_id, service_instance=service, metadata=self.test_metadata
            )

        # 执行批量健康检查
        health_results = self.facade.health_check_all()

        # 验证健康检查结果
        self.assertTrue(health_results["healthy_service"])
        self.assertFalse(health_results["unhealthy_service"])

    def test_get_service_count_by_type(self):
        """测试按类型获取服务数量"""
        # 注册不同数量的各类型服务
        # 数据服务：2个
        for i in range(2):
            self.facade.register_data_service(
                service_id=f"data_service_{i}", service_instance=Mock(), metadata=self.test_metadata
            )

        # UI服务：1个
        self.facade.register_ui_service(
            service_id="ui_service_1", service_instance=Mock(), metadata=self.test_metadata
        )

        # 策略服务：3个
        for i in range(3):
            self.facade.register_strategy_service(
                service_id=f"strategy_service_{i}",
                service_instance=Mock(),
                metadata=self.test_metadata,
            )

        # 获取服务数量统计
        service_counts = self.facade.get_service_count_by_type()

        # 验证数量
        self.assertEqual(service_counts[ServiceType.DATA_SERVICE], 2)
        self.assertEqual(service_counts[ServiceType.UI_SERVICE], 1)
        self.assertEqual(service_counts[ServiceType.STRATEGY_SERVICE], 3)
        self.assertEqual(service_counts[ServiceType.BACKGROUND_SERVICE], 0)

    def test_caching_mechanism(self):
        """测试缓存机制"""
        service_id = "cached_service"

        # 注册服务
        self.facade.register_data_service(
            service_id=service_id, service_instance=self.test_service, metadata=self.test_metadata
        )

        # 第一次获取服务（应该从注册表获取并缓存）
        service1 = self.facade.get_service(service_id)
        self.assertEqual(service1, self.test_service)

        # 第二次获取服务（应该从缓存获取）
        service2 = self.facade.get_service(service_id)
        self.assertEqual(service2, self.test_service)
        self.assertEqual(service1, service2)

        # 验证缓存信息
        facade_info = self.facade.get_facade_info()
        self.assertGreater(facade_info["cache_hits"], 0)

    def test_cache_invalidation(self):
        """测试缓存失效"""
        service_id = "cache_invalidation_service"

        # 注册服务
        self.facade.register_data_service(
            service_id=service_id, service_instance=self.test_service, metadata=self.test_metadata
        )

        # 获取服务（缓存）
        service1 = self.facade.get_service(service_id)
        self.assertIsNotNone(service1)

        # 注销服务（应该清除缓存）
        self.facade.unregister_service(service_id)

        # 再次获取服务（应该返回None）
        service2 = self.facade.get_service(service_id)
        self.assertIsNone(service2)

    def test_clear_cache(self):
        """测试清除缓存"""
        service_id = "cache_clear_service"

        # 注册服务并获取（建立缓存）
        self.facade.register_data_service(
            service_id=service_id, service_instance=self.test_service, metadata=self.test_metadata
        )
        self.facade.get_service(service_id)

        # 验证缓存存在
        facade_info = self.facade.get_facade_info()
        initial_cache_size = facade_info["cache_size"]
        self.assertGreater(initial_cache_size, 0)

        # 清除缓存
        self.facade.clear_cache()

        # 验证缓存已清除
        facade_info = self.facade.get_facade_info()
        self.assertEqual(facade_info["cache_size"], 0)

    def test_facade_info(self):
        """测试门面信息获取"""
        # 注册一些服务
        self.facade.register_data_service(
            service_id="info_test_service",
            service_instance=self.test_service,
            metadata=self.test_metadata,
        )

        # 获取服务以建立缓存
        self.facade.get_service("info_test_service")

        # 获取门面信息
        facade_info = self.facade.get_facade_info()

        # 验证信息内容
        self.assertIn("total_services", facade_info)
        self.assertIn("cache_size", facade_info)
        self.assertIn("cache_hits", facade_info)
        self.assertIn("cache_misses", facade_info)
        self.assertIn("last_updated", facade_info)

        # 验证数值
        self.assertGreaterEqual(facade_info["total_services"], 1)
        self.assertGreaterEqual(facade_info["cache_hits"], 0)

    def test_concurrent_operations(self):
        """测试并发操作"""
        num_threads = 5
        services_per_thread = 3
        results = []

        def register_and_get_services(thread_id):
            """在线程中注册和获取服务"""
            thread_results = []

            # 注册服务
            for i in range(services_per_thread):
                service_id = f"concurrent_service_{thread_id}_{i}"
                try:
                    result = self.facade.register_data_service(
                        service_id=service_id, service_instance=Mock(), metadata=self.test_metadata
                    )
                    thread_results.append(("register", service_id, result))
                except Exception as e:
                    thread_results.append(("register", service_id, False, str(e)))

            # 获取服务
            for i in range(services_per_thread):
                service_id = f"concurrent_service_{thread_id}_{i}"
                try:
                    service = self.facade.get_service(service_id)
                    thread_results.append(("get", service_id, service is not None))
                except Exception as e:
                    thread_results.append(("get", service_id, False, str(e)))

            results.extend(thread_results)

        # 创建并启动线程
        threads = []
        for i in range(num_threads):
            thread = threading.Thread(target=register_and_get_services, args=(i,))
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证结果
        register_results = [r for r in results if r[0] == "register" and len(r) == 3 and r[2]]
        get_results = [r for r in results if r[0] == "get" and len(r) == 3 and r[2]]

        expected_count = num_threads * services_per_thread
        self.assertEqual(len(register_results), expected_count)
        self.assertEqual(len(get_results), expected_count)

    def test_error_handling(self):
        """测试错误处理"""
        # 测试注册None服务
        with self.assertRaises(ServiceRegistrationError):
            self.facade.register_data_service(
                service_id="none_service", service_instance=None, metadata=self.test_metadata
            )

        # 测试注册空ID服务
        with self.assertRaises(ServiceRegistrationError):
            self.facade.register_data_service(
                service_id="", service_instance=self.test_service, metadata=self.test_metadata
            )

        # 测试获取不存在的服务
        service = self.facade.get_service("nonexistent_service")
        self.assertIsNone(service)

        # 测试注销不存在的服务
        result = self.facade.unregister_service("nonexistent_service")
        self.assertFalse(result)


if __name__ == "__main__":
    unittest.main()
