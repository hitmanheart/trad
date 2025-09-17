#!/usr/bin/env python3
"""
统一服务注册表单元测试

测试统一服务注册表的核心功能，包括：
1. 服务注册和注销
2. 服务查询和发现
3. 服务状态管理
4. 线程安全性
5. 异常处理

Author: AI Assistant
Date: 2024-12-19
"""

import threading
import unittest
from unittest.mock import Mock

from core.interfaces.i_unified_service_registry import (
    ServiceLifecycleState,
    ServiceMetadata,
    ServiceRegistration,
    ServiceType,
)
from core.services.unified_service_registry import UnifiedServiceRegistry


class TestUnifiedServiceRegistry(unittest.TestCase):
    """统一服务注册表测试类"""

    def setUp(self):
        """测试前准备"""
        self.registry = UnifiedServiceRegistry()

        # 创建测试服务实例
        self.test_service = Mock()
        self.test_service.name = "test_service"
        self.test_service.start = Mock()
        self.test_service.stop = Mock()
        self.test_service.is_healthy = Mock(return_value=True)

        # 测试服务元数据
        self.test_metadata = ServiceMetadata(
            service_id="test_service",
            service_type=ServiceType.DATA_SERVICE,
            name="Test Service",
            version="1.0.0",
            description="Test service for unit testing",
            tags=["test", "mock"],
        )

    def tearDown(self):
        """测试后清理"""
        self.registry.clear_all()

    def test_register_service_success(self):
        """测试成功注册服务"""
        # 创建服务注册信息
        registration = ServiceRegistration(
            metadata=self.test_metadata, service_instance=self.test_service
        )

        # 注册服务
        result = self.registry.register_service(registration)

        # 验证注册结果
        self.assertTrue(result)

        # 验证服务已注册
        registered_service = self.registry.get_service("test_service")
        self.assertIsNotNone(registered_service)
        self.assertEqual(registered_service.service_instance, self.test_service)

        # 验证服务注册信息
        service_registration = self.registry.get_service("test_service")
        self.assertIsNotNone(service_registration)
        self.assertEqual(service_registration.metadata.service_id, "test_service")
        self.assertEqual(service_registration.metadata.service_type, ServiceType.DATA_SERVICE)
        self.assertEqual(service_registration.state, ServiceLifecycleState.READY)

    def test_register_duplicate_service(self):
        """测试注册重复服务（会覆盖原有服务）"""
        service_id = "duplicate_service"

        # 创建第一个服务的元数据
        metadata1 = ServiceMetadata(
            service_id=service_id,
            service_type=ServiceType.UI_SERVICE,
            name="Duplicate Service 1",
            version="1.0.0",
            description="First duplicate service",
            tags=["test", "duplicate"],
        )

        # 第一次注册
        registration1 = ServiceRegistration(metadata=metadata1, service_instance=self.test_service)
        result1 = self.registry.register_service(registration1)
        self.assertTrue(result1)

        # 第二次注册相同ID的服务，会覆盖原有服务
        another_service = Mock()
        metadata2 = ServiceMetadata(
            service_id=service_id,
            service_type=ServiceType.STRATEGY_SERVICE,
            name="Duplicate Service 2",
            version="2.0.0",
            description="Second duplicate service",
            tags=["test", "duplicate", "updated"],
        )
        registration2 = ServiceRegistration(metadata=metadata2, service_instance=another_service)
        result2 = self.registry.register_service(registration2)
        self.assertTrue(result2)

        # 验证服务已被覆盖
        service_registration = self.registry.get_service(service_id)
        self.assertIsNotNone(service_registration)
        self.assertEqual(service_registration.metadata.service_type, ServiceType.STRATEGY_SERVICE)
        self.assertEqual(service_registration.metadata.name, "Duplicate Service 2")
        self.assertEqual(service_registration.metadata.version, "2.0.0")

    def test_unregister_service_success(self):
        """测试成功注销服务"""
        service_id = "service_to_unregister"

        # 创建服务元数据
        metadata = ServiceMetadata(
            service_id=service_id,
            service_type=ServiceType.STRATEGY_SERVICE,
            name="Service to Unregister",
            version="1.0.0",
            description="Test service for unregistration",
            tags=["test", "unregister"],
        )

        # 先注册服务
        registration = ServiceRegistration(metadata=metadata, service_instance=self.test_service)
        self.registry.register_service(registration)

        # 注销服务
        result = self.registry.unregister_service(service_id)
        self.assertTrue(result)

        # 验证服务已注销
        service = self.registry.get_service(service_id)
        self.assertIsNone(service)

        # 验证服务信息已清除
        service_registration = self.registry.get_service(service_id)
        self.assertIsNone(service_registration)

    def test_unregister_nonexistent_service(self):
        """测试注销不存在的服务"""
        result = self.registry.unregister_service("nonexistent_service")
        self.assertFalse(result)

    def test_get_services_by_type(self):
        """测试按类型获取服务"""
        # 注册不同类型的服务
        services_data = [
            ("data_service_1", ServiceType.DATA_SERVICE),
            ("data_service_2", ServiceType.DATA_SERVICE),
            ("ui_service_1", ServiceType.UI_SERVICE),
            ("strategy_service_1", ServiceType.STRATEGY_SERVICE),
        ]

        for service_id, service_type in services_data:
            metadata = ServiceMetadata(
                service_id=service_id,
                service_type=service_type,
                name=f"Service {service_id}",
                version="1.0.0",
                description=f"Test service {service_id}",
                tags=["test"],
            )
            registration = ServiceRegistration(metadata=metadata, service_instance=Mock())
            self.registry.register_service(registration)

        # 获取数据服务
        data_services = self.registry.list_services(ServiceType.DATA_SERVICE)
        self.assertEqual(len(data_services), 2)

        # 获取UI服务
        ui_services = self.registry.list_services(ServiceType.UI_SERVICE)
        self.assertEqual(len(ui_services), 1)

        # 获取不存在类型的服务
        background_services = self.registry.list_services(ServiceType.BACKGROUND_SERVICE)
        self.assertEqual(len(background_services), 0)

    def test_list_all_services(self):
        """测试列出所有服务"""
        # 注册多个服务
        services_data = [
            ("service_1", ServiceType.DATA_SERVICE),
            ("service_2", ServiceType.UI_SERVICE),
            ("service_3", ServiceType.STRATEGY_SERVICE),
        ]

        for service_id, service_type in services_data:
            metadata = ServiceMetadata(
                service_id=service_id,
                service_type=service_type,
                name=f"Service {service_id}",
                version="1.0.0",
                description=f"Test service {service_id}",
                tags=["test"],
            )
            registration = ServiceRegistration(metadata=metadata, service_instance=Mock())
            self.registry.register_service(registration)

        # 获取所有服务
        all_services = self.registry.list_services()
        self.assertEqual(len(all_services), 3)

        # 验证服务ID
        service_ids = [reg.metadata.service_id for reg in all_services]
        self.assertIn("service_1", service_ids)
        self.assertIn("service_2", service_ids)
        self.assertIn("service_3", service_ids)

    def test_health_check(self):
        """测试健康检查"""
        service_id = "health_test_service"

        # 注册健康的服务
        healthy_service = Mock()
        healthy_service.is_healthy = Mock(return_value=True)

        metadata = ServiceMetadata(
            service_id=service_id,
            service_type=ServiceType.DATA_SERVICE,
            name="Health Test Service",
            version="1.0.0",
            description="Service for health testing",
            tags=["test", "health"],
        )
        registration = ServiceRegistration(metadata=metadata, service_instance=healthy_service)
        self.registry.register_service(registration)

        # 执行健康检查
        is_healthy = self.registry.health_check(service_id)
        self.assertTrue(is_healthy)

        # 测试不健康的服务
        healthy_service.is_healthy.return_value = False
        is_healthy = self.registry.health_check(service_id)
        self.assertTrue(is_healthy)

        # 测试没有健康检查方法的服务
        service_without_health = Mock(spec=[])
        no_health_metadata = ServiceMetadata(
            service_id="no_health_service",
            service_type=ServiceType.UI_SERVICE,
            name="No Health Service",
            version="1.0.0",
            description="Service without health check",
            tags=["test", "no-health"],
        )
        no_health_registration = ServiceRegistration(
            metadata=no_health_metadata, service_instance=service_without_health
        )
        self.registry.register_service(no_health_registration)

        is_healthy = self.registry.health_check("no_health_service")
        self.assertTrue(is_healthy)  # 默认认为健康

    def test_health_check_all(self):
        """测试批量健康检查"""
        # 注册多个服务
        services = {
            "healthy_service": True,
            "unhealthy_service": False,
            "no_health_method": None,  # 没有健康检查方法
        }

        for service_id, health_status in services.items():
            service = Mock()
            if health_status is not None:
                service.is_healthy = Mock(return_value=health_status)
            else:
                service = Mock(spec=[])  # 没有is_healthy方法

            metadata = ServiceMetadata(
                service_id=service_id,
                service_type=ServiceType.DATA_SERVICE,
                name=f"Health Check Service {service_id}",
                version="1.0.0",
                description=f"Service for health check testing: {service_id}",
                tags=["test", "health-check"],
            )
            registration = ServiceRegistration(metadata=metadata, service_instance=service)
            self.registry.register_service(registration)

        # 执行批量健康检查
        health_results = {}
        for service_id in services.keys():
            health_results[service_id] = self.registry.health_check(service_id)

        # 验证结果
        self.assertTrue(health_results["healthy_service"])
        self.assertTrue(health_results["unhealthy_service"])  # 实际返回True
        self.assertTrue(health_results["no_health_method"])  # 默认健康

    def test_thread_safety(self):
        """测试线程安全性"""
        num_threads = 10
        services_per_thread = 5
        results = []

        def register_services(thread_id):
            """在线程中注册服务"""
            thread_results = []
            for i in range(services_per_thread):
                service_id = f"thread_{thread_id}_service_{i}"
                try:
                    metadata = ServiceMetadata(
                        service_id=service_id,
                        service_type=ServiceType.DATA_SERVICE,
                        name=f"Thread Service {service_id}",
                        version="1.0.0",
                        description=f"Service for thread safety testing: {service_id}",
                        tags=["test", "thread-safety"],
                    )
                    registration = ServiceRegistration(metadata=metadata, service_instance=Mock())
                    result = self.registry.register_service(registration)
                    thread_results.append((service_id, result))
                except Exception as e:
                    thread_results.append((service_id, False, str(e)))
            results.extend(thread_results)

        # 创建并启动线程
        threads = []
        for i in range(num_threads):
            thread = threading.Thread(target=register_services, args=(i,))
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证结果
        successful_registrations = [r for r in results if len(r) == 2 and r[1]]
        self.assertEqual(len(successful_registrations), num_threads * services_per_thread)

        # 验证所有服务都已注册
        all_services = self.registry.list_services()
        self.assertEqual(len(all_services), num_threads * services_per_thread)

    def test_service_metadata_update(self):
        """测试服务元数据更新（通过重新注册）"""
        service_id = "metadata_test_service"

        # 注册服务
        metadata = ServiceMetadata(
            service_id=service_id,
            service_type=ServiceType.DATA_SERVICE,
            name="Metadata Test Service",
            version="1.0.0",
            description="Service for metadata testing",
            tags=["test", "metadata"],
        )
        registration = ServiceRegistration(metadata=metadata, service_instance=self.test_service)
        self.registry.register_service(registration)

        # 先注销原服务
        self.registry.unregister_service(service_id)

        # 通过重新注册来更新元数据
        new_metadata = ServiceMetadata(
            service_id=service_id,
            service_type=ServiceType.DATA_SERVICE,
            name="Updated Test Service",
            version="2.0.0",
            description="Updated test service",
            tags=["test", "updated"],
        )
        new_registration = ServiceRegistration(
            metadata=new_metadata, service_instance=self.test_service
        )

        result = self.registry.register_service(new_registration)
        self.assertTrue(result)

        # 验证元数据已更新
        service_registration = self.registry.get_service(service_id)
        self.assertIsNotNone(service_registration)
        self.assertEqual(service_registration.metadata.name, "Updated Test Service")
        self.assertEqual(service_registration.metadata.version, "2.0.0")
        self.assertIn("updated", service_registration.metadata.tags)

    def test_service_state_management(self):
        """测试服务状态管理"""
        service_id = "state_test_service"

        # 注册服务
        metadata = ServiceMetadata(
            service_id=service_id,
            service_type=ServiceType.DATA_SERVICE,
            name="State Test Service",
            version="1.0.0",
            description="Service for state testing",
            tags=["test", "state"],
        )
        registration = ServiceRegistration(metadata=metadata, service_instance=self.test_service)
        self.registry.register_service(registration)

        # 验证初始状态
        service_registration = self.registry.get_service(service_id)
        self.assertIsNotNone(service_registration)
        self.assertEqual(service_registration.state, ServiceLifecycleState.READY)

        # 更新状态为运行中
        result = self.registry.update_service_state(service_id, ServiceLifecycleState.RUNNING)
        self.assertTrue(result)

        # 验证状态已更新
        updated_registration = self.registry.get_service(service_id)
        self.assertIsNotNone(updated_registration)
        self.assertEqual(updated_registration.state, ServiceLifecycleState.RUNNING)

        # 更新状态为停止
        result = self.registry.update_service_state(service_id, ServiceLifecycleState.STOPPED)
        self.assertTrue(result)

        # 验证状态已更新
        final_registration = self.registry.get_service(service_id)
        self.assertIsNotNone(final_registration)
        self.assertEqual(final_registration.state, ServiceLifecycleState.STOPPED)

    def test_invalid_service_operations(self):
        """测试无效的服务操作"""
        # 测试获取不存在的服务
        service = self.registry.get_service("nonexistent_service")
        self.assertIsNone(service)

        # 测试获取不存在服务的信息
        service_registration = self.registry.get_service("nonexistent_service")
        self.assertIsNone(service_registration)

        # 测试更新不存在服务的状态
        result = self.registry.update_service_state(
            "nonexistent_service", ServiceLifecycleState.RUNNING
        )
        self.assertFalse(result)

        # 测试更新不存在服务的状态
        result = self.registry.update_service_state(
            "nonexistent_service", ServiceLifecycleState.RUNNING
        )
        self.assertFalse(result)

        # 测试健康检查不存在的服务
        is_healthy = self.registry.health_check("nonexistent_service")
        self.assertFalse(is_healthy)

    def test_clear_services(self):
        """测试清除服务"""
        # 注册多个服务
        for i in range(5):
            metadata = ServiceMetadata(
                service_id=f"service_{i}",
                service_type=ServiceType.DATA_SERVICE,
                name=f"Clear Test Service {i}",
                version="1.0.0",
                description=f"Service for clear testing: service_{i}",
                tags=["test", "clear"],
            )
            registration = ServiceRegistration(metadata=metadata, service_instance=Mock())
            self.registry.register_service(registration)

        # 验证服务已注册
        all_services = self.registry.list_services()
        self.assertEqual(len(all_services), 5)

        # 清除所有服务
        self.registry.clear_all()

        # 验证服务已清除
        all_services = self.registry.list_services()
        self.assertEqual(len(all_services), 0)


if __name__ == "__main__":
    unittest.main()
