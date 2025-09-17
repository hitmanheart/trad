#!/usr/bin/env python3
"""
服务注册表分层架构集成测试

测试整个服务注册表分层架构的端到端功能，包括：
1. 完整的服务生命周期管理
2. 跨层次的服务交互
3. 迁移模式的兼容性
4. 性能和稳定性
5. 错误恢复和容错

Author: AI Assistant
Date: 2024-12-19
"""

import threading
import time
import unittest
from datetime import datetime

from core.interfaces.i_unified_service_registry import (
    ServiceMetadata,
    ServiceType,
)
from core.services.service_registry_manager import (
    ServiceRegistryManager,
    initialize_service_registry,
)


class MockDataService:
    """模拟数据服务"""

    def __init__(self, name: str, config: dict = None):
        self.name = name
        self.config = config or {}
        self.is_running = False
        self.health_status = True
        self.call_count = 0

    def start(self):
        """启动服务"""
        self.is_running = True
        return True

    def stop(self):
        """停止服务"""
        self.is_running = False
        return True

    def is_healthy(self):
        """健康检查"""
        return self.health_status and self.is_running

    def process_data(self, data):
        """处理数据"""
        self.call_count += 1
        return f"Processed: {data}"

    def get_status(self):
        """获取状态"""
        return {
            "name": self.name,
            "running": self.is_running,
            "healthy": self.health_status,
            "call_count": self.call_count,
        }


class MockUIService:
    """模拟UI服务"""

    def __init__(self, component_name: str):
        self.component_name = component_name
        self.is_mounted = False
        self.render_count = 0

    def mount(self):
        """挂载组件"""
        self.is_mounted = True
        return True

    def unmount(self):
        """卸载组件"""
        self.is_mounted = False
        return True

    def is_healthy(self):
        """健康检查"""
        return self.is_mounted

    def render(self, props=None):
        """渲染组件"""
        if self.is_mounted:
            self.render_count += 1
            return f"Rendered {self.component_name} with {props}"
        return None


class MockStrategyService:
    """模拟策略服务"""

    def __init__(self, strategy_name: str):
        self.strategy_name = strategy_name
        self.is_active = False
        self.execution_count = 0
        self.last_signal = None

    def activate(self):
        """激活策略"""
        self.is_active = True
        return True

    def deactivate(self):
        """停用策略"""
        self.is_active = False
        return True

    def is_healthy(self):
        """健康检查"""
        return self.is_active

    def execute(self, market_data):
        """执行策略"""
        if self.is_active:
            self.execution_count += 1
            self.last_signal = f"Signal from {self.strategy_name} at {datetime.now()}"
            return self.last_signal
        return None


class TestServiceRegistryIntegration(unittest.TestCase):
    """服务注册表分层架构集成测试类"""

    def setUp(self):
        """测试前准备"""
        # 重置单例实例
        ServiceRegistryManager._instance = None

        # 创建测试服务实例
        self.data_service = MockDataService("TestDataService", {"timeout": 30})
        self.ui_service = MockUIService("TestUIComponent")
        self.strategy_service = MockStrategyService("TestStrategy")

        # 创建服务元数据
        self.data_metadata = ServiceMetadata(
            service_id="integration_data_service",
            service_type=ServiceType.DATA_SERVICE,
            name="Test Data Service",
            version="1.0.0",
            description="Integration test data service",
            tags=["test", "data", "integration"],
        )

        self.ui_metadata = ServiceMetadata(
            service_id="integration_ui_service",
            service_type=ServiceType.UI_SERVICE,
            name="Test UI Service",
            version="1.0.0",
            description="Integration test UI service",
            tags=["test", "ui", "integration"],
        )

        self.strategy_metadata = ServiceMetadata(
            service_id="integration_strategy_service",
            service_type=ServiceType.STRATEGY_SERVICE,
            name="Test Strategy Service",
            version="1.0.0",
            description="Integration test strategy service",
            tags=["test", "strategy", "integration"],
        )

    def tearDown(self):
        """测试后清理"""
        # 重置单例实例
        ServiceRegistryManager._instance = None

    def test_complete_service_lifecycle(self):
        """测试完整的服务生命周期"""
        # 初始化服务注册表管理器
        manager = initialize_service_registry(migration_mode=False)

        # 1. 注册服务
        data_service_id = "integration_data_service"
        ui_service_id = "integration_ui_service"
        strategy_service_id = "integration_strategy_service"

        # 注册数据服务
        result = manager.register_service(
            service_type=ServiceType.DATA_SERVICE,
            service_id=data_service_id,
            service_instance=self.data_service,
            metadata=self.data_metadata,
        )
        self.assertTrue(result)

        # 注册UI服务
        result = manager.register_service(
            service_type=ServiceType.UI_SERVICE,
            service_id=ui_service_id,
            service_instance=self.ui_service,
            metadata=self.ui_metadata,
        )
        self.assertTrue(result)

        # 注册策略服务
        result = manager.register_service(
            service_type=ServiceType.STRATEGY_SERVICE,
            service_id=strategy_service_id,
            service_instance=self.strategy_service,
            metadata=self.strategy_metadata,
        )
        self.assertTrue(result)

        # 2. 验证服务注册
        registered_data_service = manager.get_service(data_service_id)
        self.assertEqual(registered_data_service, self.data_service)

        registered_ui_service = manager.get_service(ui_service_id, ServiceType.UI_SERVICE)
        self.assertEqual(registered_ui_service, self.ui_service)

        registered_strategy_service = manager.get_service(
            strategy_service_id, ServiceType.STRATEGY_SERVICE
        )
        self.assertEqual(registered_strategy_service, self.strategy_service)

        # 3. 启动服务
        self.data_service.start()
        self.ui_service.mount()
        self.strategy_service.activate()

        # 4. 验证服务健康状态
        health_results = manager.health_check_all()
        if health_results:  # 如果支持健康检查
            self.assertTrue(health_results.get(data_service_id, True))
            self.assertTrue(health_results.get(ui_service_id, True))
            self.assertTrue(health_results.get(strategy_service_id, True))

        # 5. 使用服务
        # 使用数据服务
        data_result = self.data_service.process_data("test_data")
        self.assertEqual(data_result, "Processed: test_data")

        # 使用UI服务
        ui_result = self.ui_service.render({"title": "Test"})
        self.assertIsNotNone(ui_result)

        # 使用策略服务
        strategy_result = self.strategy_service.execute({"price": 100})
        self.assertIsNotNone(strategy_result)

        # 6. 获取服务统计
        stats = manager.get_service_statistics()
        self.assertIsInstance(stats, dict)

        # 7. 列出所有服务
        all_services = manager.list_services()
        if isinstance(all_services, dict):
            total_services = sum(len(services) for services in all_services.values())
            self.assertGreaterEqual(total_services, 3)

        # 8. 停止服务
        self.data_service.stop()
        self.ui_service.unmount()
        self.strategy_service.deactivate()

        # 9. 注销服务
        self.assertTrue(manager.unregister_service(data_service_id))
        self.assertTrue(manager.unregister_service(ui_service_id))
        self.assertTrue(manager.unregister_service(strategy_service_id))

        # 10. 验证服务已注销
        self.assertIsNone(manager.get_service(data_service_id))
        self.assertIsNone(manager.get_service(ui_service_id))
        self.assertIsNone(manager.get_service(strategy_service_id))

    def test_cross_layer_interaction(self):
        """测试跨层次的服务交互"""
        # 初始化管理器
        manager = initialize_service_registry(migration_mode=False)

        # 注册服务到不同层次
        services = {
            "data_processor": (ServiceType.DATA_SERVICE, self.data_service),
            "ui_dashboard": (ServiceType.UI_SERVICE, self.ui_service),
            "trading_strategy": (ServiceType.STRATEGY_SERVICE, self.strategy_service),
        }

        for service_id, (service_type, service_instance) in services.items():
            manager.register_service(
                service_type=service_type, service_id=service_id, service_instance=service_instance
            )

        # 模拟跨服务交互场景
        # 1. 策略服务获取数据服务处理的数据
        data_service = manager.get_service("data_processor")
        self.assertIsNotNone(data_service)

        # 启动数据服务
        data_service.start()
        processed_data = data_service.process_data("market_data")

        # 2. 策略服务使用处理后的数据
        strategy_service = manager.get_service("trading_strategy")
        self.assertIsNotNone(strategy_service)

        strategy_service.activate()
        signal = strategy_service.execute(processed_data)

        # 3. UI服务显示策略信号
        ui_service = manager.get_service("ui_dashboard")
        self.assertIsNotNone(ui_service)

        ui_service.mount()
        ui_result = ui_service.render({"signal": signal})

        # 验证交互结果
        self.assertIsNotNone(processed_data)
        self.assertIsNotNone(signal)
        self.assertIsNotNone(ui_result)

        # 验证服务状态
        self.assertTrue(data_service.is_running)
        self.assertTrue(strategy_service.is_active)
        self.assertTrue(ui_service.is_mounted)

    def test_concurrent_service_operations(self):
        """测试并发服务操作"""
        manager = initialize_service_registry(migration_mode=False)

        num_threads = 10
        services_per_thread = 5
        results = []

        def concurrent_operations(thread_id):
            """并发操作函数"""
            thread_results = []

            # 注册服务
            for i in range(services_per_thread):
                service_id = f"concurrent_service_{thread_id}_{i}"
                service_type = [
                    ServiceType.DATA_SERVICE,
                    ServiceType.UI_SERVICE,
                    ServiceType.STRATEGY_SERVICE,
                ][i % 3]

                if service_type == ServiceType.DATA_SERVICE:
                    service_instance = MockDataService(f"DataService_{thread_id}_{i}")
                elif service_type == ServiceType.UI_SERVICE:
                    service_instance = MockUIService(f"UIService_{thread_id}_{i}")
                else:
                    service_instance = MockStrategyService(f"StrategyService_{thread_id}_{i}")

                try:
                    result = manager.register_service(
                        service_type=service_type,
                        service_id=service_id,
                        service_instance=service_instance,
                    )
                    thread_results.append(("register", service_id, result))

                    # 立即获取服务验证
                    retrieved = manager.get_service(service_id)
                    thread_results.append(("get", service_id, retrieved is not None))

                except Exception as e:
                    thread_results.append(("error", service_id, str(e)))

            results.extend(thread_results)

        # 启动并发线程
        threads = []
        for i in range(num_threads):
            thread = threading.Thread(target=concurrent_operations, args=(i,))
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证结果
        register_results = [r for r in results if r[0] == "register" and r[2]]
        get_results = [r for r in results if r[0] == "get" and r[2]]
        error_results = [r for r in results if r[0] == "error"]

        # 验证成功率
        expected_operations = num_threads * services_per_thread
        self.assertEqual(len(register_results), expected_operations)
        self.assertEqual(len(get_results), expected_operations)
        self.assertEqual(len(error_results), 0)

        # 验证最终状态
        all_services = manager.list_services()
        if isinstance(all_services, dict):
            total_registered = sum(len(services) for services in all_services.values())
            self.assertEqual(total_registered, expected_operations)

    def test_service_dependency_management(self):
        """测试服务依赖管理"""
        manager = initialize_service_registry(migration_mode=False)

        # 创建有依赖关系的服务
        # 数据服务 -> 策略服务 -> UI服务

        # 1. 注册基础数据服务
        data_service_id = "base_data_service"
        manager.register_service(
            service_type=ServiceType.DATA_SERVICE,
            service_id=data_service_id,
            service_instance=self.data_service,
        )

        # 2. 注册依赖数据服务的策略服务
        strategy_service_id = "dependent_strategy_service"
        manager.register_service(
            service_type=ServiceType.STRATEGY_SERVICE,
            service_id=strategy_service_id,
            service_instance=self.strategy_service,
        )

        # 3. 注册依赖策略服务的UI服务
        ui_service_id = "dependent_ui_service"
        manager.register_service(
            service_type=ServiceType.UI_SERVICE,
            service_id=ui_service_id,
            service_instance=self.ui_service,
        )

        # 4. 按依赖顺序启动服务
        # 启动数据服务
        data_service = manager.get_service(data_service_id)
        data_service.start()
        self.assertTrue(data_service.is_running)

        # 启动策略服务（依赖数据服务）
        strategy_service = manager.get_service(strategy_service_id)
        if data_service.is_healthy():
            strategy_service.activate()
            self.assertTrue(strategy_service.is_active)

        # 启动UI服务（依赖策略服务）
        ui_service = manager.get_service(ui_service_id)
        if strategy_service.is_healthy():
            ui_service.mount()
            self.assertTrue(ui_service.is_mounted)

        # 5. 测试依赖链的数据流
        # 数据服务处理数据
        raw_data = "market_tick_data"
        processed_data = data_service.process_data(raw_data)

        # 策略服务使用处理后的数据
        strategy_signal = strategy_service.execute(processed_data)

        # UI服务显示策略信号
        ui_output = ui_service.render({"signal": strategy_signal, "data": processed_data})

        # 验证数据流
        self.assertIsNotNone(processed_data)
        self.assertIsNotNone(strategy_signal)
        self.assertIsNotNone(ui_output)

        # 6. 测试依赖服务的健康检查
        health_results = manager.health_check_all()
        if health_results:
            # 所有服务都应该是健康的
            for service_id in [data_service_id, strategy_service_id, ui_service_id]:
                if service_id in health_results:
                    self.assertTrue(health_results[service_id])

    def test_error_recovery_and_fault_tolerance(self):
        """测试错误恢复和容错能力"""
        manager = initialize_service_registry(migration_mode=False)

        # 注册服务
        service_id = "fault_tolerant_service"
        manager.register_service(
            service_type=ServiceType.DATA_SERVICE,
            service_id=service_id,
            service_instance=self.data_service,
        )

        # 1. 测试服务故障恢复
        self.data_service.start()
        self.assertTrue(self.data_service.is_healthy())

        # 模拟服务故障
        self.data_service.health_status = False
        self.assertFalse(self.data_service.is_healthy())

        # 服务恢复
        self.data_service.health_status = True
        self.assertTrue(self.data_service.is_healthy())

        # 2. 测试服务重新注册
        # 注销服务
        manager.unregister_service(service_id)
        self.assertIsNone(manager.get_service(service_id))

        # 重新注册相同ID的服务
        new_service = MockDataService("RecoveredDataService")
        result = manager.register_service(
            service_type=ServiceType.DATA_SERVICE,
            service_id=service_id,
            service_instance=new_service,
        )
        self.assertTrue(result)

        # 验证新服务已注册
        recovered_service = manager.get_service(service_id)
        self.assertEqual(recovered_service, new_service)
        self.assertNotEqual(recovered_service, self.data_service)

        # 3. 测试并发错误处理
        error_count = 0
        success_count = 0

        def error_prone_operation(operation_id):
            """容易出错的操作"""
            nonlocal error_count, success_count

            try:
                # 模拟随机错误
                if operation_id % 3 == 0:
                    raise Exception(f"Simulated error in operation {operation_id}")

                # 正常操作
                temp_service_id = f"temp_service_{operation_id}"
                result = manager.register_service(
                    service_type=ServiceType.UI_SERVICE,
                    service_id=temp_service_id,
                    service_instance=MockUIService(f"TempUI_{operation_id}"),
                )

                if result:
                    success_count += 1
                    # 立即注销以避免冲突
                    manager.unregister_service(temp_service_id)

            except Exception:
                error_count += 1

        # 并发执行容易出错的操作
        threads = []
        for i in range(15):
            thread = threading.Thread(target=error_prone_operation, args=(i,))
            threads.append(thread)
            thread.start()

        for thread in threads:
            thread.join()

        # 验证错误处理
        self.assertEqual(error_count, 5)  # 每3个操作有1个错误
        self.assertEqual(success_count, 10)  # 其余操作成功

    def test_performance_and_scalability(self):
        """测试性能和可扩展性"""
        manager = initialize_service_registry(migration_mode=False)

        # 1. 测试大量服务注册的性能
        num_services = 1000
        start_time = time.time()

        for i in range(num_services):
            service_type = [
                ServiceType.DATA_SERVICE,
                ServiceType.UI_SERVICE,
                ServiceType.STRATEGY_SERVICE,
            ][i % 3]
            service_id = f"perf_test_service_{i}"

            if service_type == ServiceType.DATA_SERVICE:
                service_instance = MockDataService(f"PerfDataService_{i}")
            elif service_type == ServiceType.UI_SERVICE:
                service_instance = MockUIService(f"PerfUIService_{i}")
            else:
                service_instance = MockStrategyService(f"PerfStrategyService_{i}")

            manager.register_service(
                service_type=service_type, service_id=service_id, service_instance=service_instance
            )

        registration_time = time.time() - start_time

        # 2. 测试服务查询性能
        start_time = time.time()

        for i in range(0, num_services, 10):  # 查询每10个服务中的1个
            service_id = f"perf_test_service_{i}"
            service = manager.get_service(service_id)
            self.assertIsNotNone(service)

        query_time = time.time() - start_time

        # 3. 测试批量操作性能
        start_time = time.time()
        all_services = manager.list_services()
        list_time = time.time() - start_time

        # 4. 验证性能指标
        # 注册性能：应该能在合理时间内完成
        self.assertLess(
            registration_time,
            10.0,
            f"Registration took {registration_time:.2f}s for {num_services} services",
        )

        # 查询性能：应该很快
        self.assertLess(
            query_time, 1.0, f"Query took {query_time:.2f}s for {num_services // 10} lookups"
        )

        # 列表性能：应该在合理时间内完成
        self.assertLess(list_time, 2.0, f"List operation took {list_time:.2f}s")

        # 验证服务数量
        if isinstance(all_services, dict):
            total_services = sum(len(services) for services in all_services.values())
            self.assertEqual(total_services, num_services)

        # 5. 清理性能测试
        start_time = time.time()
        for i in range(num_services):
            service_id = f"perf_test_service_{i}"
            manager.unregister_service(service_id)

        cleanup_time = time.time() - start_time
        self.assertLess(
            cleanup_time, 5.0, f"Cleanup took {cleanup_time:.2f}s for {num_services} services"
        )

    def test_memory_management(self):
        """测试内存管理"""
        manager = initialize_service_registry(migration_mode=False)

        # 注册大量服务然后注销，检查内存是否正确释放
        num_cycles = 10
        services_per_cycle = 100

        for cycle in range(num_cycles):
            # 注册服务
            service_ids = []
            for i in range(services_per_cycle):
                service_id = f"memory_test_service_{cycle}_{i}"
                service_ids.append(service_id)

                manager.register_service(
                    service_type=ServiceType.DATA_SERVICE,
                    service_id=service_id,
                    service_instance=MockDataService(f"MemoryTestService_{cycle}_{i}"),
                )

            # 验证服务已注册
            for service_id in service_ids:
                self.assertIsNotNone(manager.get_service(service_id))

            # 注销所有服务
            for service_id in service_ids:
                result = manager.unregister_service(service_id)
                self.assertTrue(result)

            # 验证服务已注销
            for service_id in service_ids:
                self.assertIsNone(manager.get_service(service_id))

        # 验证最终状态
        all_services = manager.list_services()
        if isinstance(all_services, dict):
            total_services = sum(len(services) for services in all_services.values())
            # 应该没有残留的测试服务
            remaining_test_services = 0
            for service_type, services in all_services.items():
                for service_reg in services:
                    if "memory_test_service" in service_reg.service_id:
                        remaining_test_services += 1

            self.assertEqual(
                remaining_test_services,
                0,
                "Memory leak detected: test services not properly cleaned up",
            )


if __name__ == "__main__":
    unittest.main()
