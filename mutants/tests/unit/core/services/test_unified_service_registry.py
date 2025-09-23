#!/usr/bin/env python3
"""
统一服务注册表测试

测试UnifiedServiceRegistry的核心功能:
1. 服务注册与注销
2. 线程安全的并发访问
3. 服务状态管理和生命周期
4. 健康检查机制
5. 事件监听和通知
"""

import threading
from unittest.mock import Mock, patch

import pytest

from core.interfaces.i_unified_service_registry import (
    ServiceLifecycleState,
    ServiceMetadata,
    ServiceRegistration,
    ServiceType,
)
from core.services.unified_service_registry import UnifiedServiceRegistry


class TestUnifiedServiceRegistry:
    """统一服务注册表测试类"""

    def setup_method(self):
        """测试前置设置"""
        self.registry = UnifiedServiceRegistry("test_registry")

        # 创建测试服务元数据
        self.test_metadata = ServiceMetadata(
            service_id="test_service",
            service_type=ServiceType.BACKGROUND_SERVICE,
            name="测试服务",
            description="测试用服务",
            version="1.0.0",
        )

        # 创建测试服务实例
        self.test_service = Mock()
        self.test_service.start = Mock()
        self.test_service.stop = Mock()
        self.test_service.is_healthy = Mock(return_value=True)

    def test_initialization(self):
        """测试注册表初始化"""
        registry = UnifiedServiceRegistry("custom_registry")

        # 验证初始化状态
        assert registry._registry_name == "custom_registry"
        assert len(registry._services) == 0
        assert hasattr(registry, "_lock")
        assert len(registry._health_checkers) == 0
        assert len(registry._event_listeners) == 0

    def test_register_service_success(self):
        """测试成功注册服务"""
        registration = ServiceRegistration(
            metadata=self.test_metadata,
            service_instance=self.test_service,
            state=ServiceLifecycleState.INITIALIZING,
        )

        result = self.registry.register_service(registration)

        # 验证注册成功
        assert result is True
        assert "test_service" in self.registry._services

        # 验证服务状态更新
        stored_registration = self.registry._services["test_service"]
        assert stored_registration.state == ServiceLifecycleState.READY
        assert stored_registration.metadata.updated_at is not None

    def test_register_service_override_existing(self):
        """测试覆盖已存在的服务"""
        # 先注册一个服务
        registration1 = ServiceRegistration(
            metadata=self.test_metadata,
            service_instance=self.test_service,
            state=ServiceLifecycleState.READY,
        )
        self.registry.register_service(registration1)

        # 注册同ID的新服务
        new_service = Mock()
        new_metadata = ServiceMetadata(
            service_id="test_service",
            service_type=ServiceType.UI_SERVICE,
            name="新测试服务",
            description="新的测试服务",
            version="2.0.0",
        )

        registration2 = ServiceRegistration(
            metadata=new_metadata,
            service_instance=new_service,
            state=ServiceLifecycleState.INITIALIZING,
        )

        result = self.registry.register_service(registration2)

        # 验证覆盖成功
        assert result is True
        stored_registration = self.registry._services["test_service"]
        assert stored_registration.metadata.name == "新测试服务"
        assert stored_registration.metadata.version == "2.0.0"

    def test_unregister_service_success(self):
        """测试成功注销服务"""
        # 先注册服务
        registration = ServiceRegistration(
            metadata=self.test_metadata,
            service_instance=self.test_service,
            state=ServiceLifecycleState.READY,
        )
        self.registry.register_service(registration)

        # 注销服务
        result = self.registry.unregister_service("test_service")

        # 验证注销成功
        assert result is True
        assert "test_service" not in self.registry._services

    def test_unregister_service_not_found(self):
        """测试注销不存在的服务"""
        result = self.registry.unregister_service("non_existent_service")

        # 验证返回False
        assert result is False

    def test_get_service_success(self):
        """测试成功获取服务"""
        # 先注册服务
        registration = ServiceRegistration(
            metadata=self.test_metadata,
            service_instance=self.test_service,
            state=ServiceLifecycleState.READY,
        )
        self.registry.register_service(registration)

        # 获取服务
        result = self.registry.get_service("test_service")

        # 验证获取成功
        assert result is not None
        assert result.metadata.service_id == "test_service"
        assert result.service_instance == self.test_service

    def test_get_service_not_found(self):
        """测试获取不存在的服务"""
        result = self.registry.get_service("non_existent_service")

        # 验证返回None
        assert result is None

    def test_list_services_empty(self):
        """测试列出空服务列表"""
        result = self.registry.list_services()

        # 验证返回空列表
        assert isinstance(result, list)
        assert len(result) == 0

    def test_list_services_with_data(self):
        """测试列出包含数据的服务列表"""
        # 注册多个服务
        for i in range(3):
            metadata = ServiceMetadata(
                service_id=f"service_{i}",
                service_type=ServiceType.BACKGROUND_SERVICE,
                name=f"服务{i}",
                description=f"测试服务{i}",
                version="1.0.0",
            )

            registration = ServiceRegistration(
                metadata=metadata, service_instance=Mock(), state=ServiceLifecycleState.READY
            )

            self.registry.register_service(registration)

        # 列出服务
        result = self.registry.list_services()

        # 验证结果
        assert len(result) == 3
        service_ids = [reg.metadata.service_id for reg in result]
        assert "service_0" in service_ids
        assert "service_1" in service_ids
        assert "service_2" in service_ids

    def test_list_services_by_type(self):
        """测试按类型列出服务"""
        # 注册不同类型的服务
        background_metadata = ServiceMetadata(
            service_id="background_service",
            service_type=ServiceType.BACKGROUND_SERVICE,
            name="后台服务",
            description="后台服务",
            version="1.0.0",
        )

        api_metadata = ServiceMetadata(
            service_id="api_service",
            service_type=ServiceType.UI_SERVICE,
            name="API服务",
            description="API服务",
            version="1.0.0",
        )

        # 注册服务
        self.registry.register_service(
            ServiceRegistration(
                metadata=background_metadata,
                service_instance=Mock(),
                state=ServiceLifecycleState.READY,
            )
        )

        self.registry.register_service(
            ServiceRegistration(
                metadata=api_metadata, service_instance=Mock(), state=ServiceLifecycleState.READY
            )
        )

        # 按类型查询
        background_services = self.registry.list_services(ServiceType.BACKGROUND_SERVICE)
        api_services = self.registry.list_services(ServiceType.UI_SERVICE)

        # 验证结果
        assert len(background_services) == 1
        assert background_services[0].metadata.service_id == "background_service"

        assert len(api_services) == 1
        assert api_services[0].metadata.service_id == "api_service"

    def test_update_service_state(self):
        """测试更新服务状态"""
        # 先注册服务
        registration = ServiceRegistration(
            metadata=self.test_metadata,
            service_instance=self.test_service,
            state=ServiceLifecycleState.READY,
        )
        self.registry.register_service(registration)

        # 更新状态
        result = self.registry.update_service_state("test_service", ServiceLifecycleState.RUNNING)

        # 验证状态更新
        assert result is True
        stored_registration = self.registry._services["test_service"]
        assert stored_registration.state == ServiceLifecycleState.RUNNING

    def test_update_service_state_not_found(self):
        """测试更新不存在服务的状态"""
        result = self.registry.update_service_state("non_existent", ServiceLifecycleState.RUNNING)

        # 验证返回False
        assert result is False

    def test_register_health_checker(self):
        """测试注册健康检查器"""
        health_checker = Mock(return_value=True)

        # 注册健康检查器 - 注意：该方法无返回值
        self.registry.register_health_checker("test_service", health_checker)

        # 验证健康检查器被注册
        assert "test_service" in self.registry._health_checkers
        assert self.registry._health_checkers["test_service"] == health_checker

    def test_check_service_health_with_checker(self):
        """测试使用健康检查器检查服务健康状态"""
        # 注册服务
        registration = ServiceRegistration(
            metadata=self.test_metadata,
            service_instance=self.test_service,
            state=ServiceLifecycleState.RUNNING,
        )
        self.registry.register_service(registration)

        # 注册健康检查器
        health_checker = Mock(return_value=True)
        self.registry.register_health_checker("test_service", health_checker)

        # 检查健康状态
        result = self.registry.health_check("test_service")

        # 验证结果
        assert result is True
        health_checker.assert_called_once_with(self.test_service)

    def test_check_service_health_without_checker(self):
        """测试没有健康检查器时的健康状态检查"""
        # 注册服务
        registration = ServiceRegistration(
            metadata=self.test_metadata,
            service_instance=self.test_service,
            state=ServiceLifecycleState.RUNNING,
        )
        self.registry.register_service(registration)

        # 检查健康状态(无健康检查器)
        result = self.registry.health_check("test_service")

        # 验证默认返回True
        assert result is True

    def test_check_service_health_service_not_found(self):
        """测试检查不存在服务的健康状态"""
        result = self.registry.health_check("non_existent")

        # 验证返回False
        assert result is False

    def test_add_event_listener(self):
        """测试添加事件监听器"""
        listener = Mock()

        self.registry.add_event_listener(listener)

        # 验证监听器被添加
        assert listener in self.registry._event_listeners

    def test_remove_event_listener(self):
        """测试移除事件监听器 - 由于实现中没有remove_event_listener方法，跳过此测试"""
        # 注意：当前UnifiedServiceRegistry实现中没有remove_event_listener方法
        # 这个测试暂时跳过，等待实现该方法
        pytest.skip("remove_event_listener方法尚未在UnifiedServiceRegistry中实现")

    def test_remove_event_listener_not_found(self):
        """测试移除不存在的事件监听器 - 由于实现中没有remove_event_listener方法，跳过此测试"""
        # 注意：当前UnifiedServiceRegistry实现中没有remove_event_listener方法
        # 这个测试暂时跳过，等待实现该方法
        pytest.skip("remove_event_listener方法尚未在UnifiedServiceRegistry中实现")

    def test_event_notification_on_register(self):
        """测试注册服务时的事件通知"""
        listener = Mock()
        self.registry.add_event_listener(listener)

        # 注册服务
        registration = ServiceRegistration(
            metadata=self.test_metadata,
            service_instance=self.test_service,
            state=ServiceLifecycleState.INITIALIZING,
        )

        with patch.object(self.registry, "_notify_state_change") as mock_notify:
            self.registry.register_service(registration)

            # 验证事件通知被调用
            mock_notify.assert_called()

    def test_concurrent_access_safety(self):
        """测试并发访问安全性"""
        results = []
        errors = []

        def register_services():
            try:
                for i in range(10):
                    metadata = ServiceMetadata(
                        service_id=f"concurrent_service_{i}_{threading.current_thread().ident}",
                        service_type=ServiceType.BACKGROUND_SERVICE,
                        name=f"并发服务{i}",
                        description=f"并发测试服务{i}",
                        version="1.0.0",
                    )

                    registration = ServiceRegistration(
                        metadata=metadata,
                        service_instance=Mock(),
                        state=ServiceLifecycleState.READY,
                    )

                    result = self.registry.register_service(registration)
                    results.append(result)
            except Exception as e:
                errors.append(e)

        # 创建多个线程并发注册服务
        threads = []
        for _ in range(5):
            thread = threading.Thread(target=register_services)
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证并发安全
        assert len(errors) == 0
        assert len(results) == 50  # 5个线程 × 10个服务
        assert all(result is True for result in results)

    def test_service_lifecycle_state_transitions(self):
        """测试服务生命周期状态转换"""
        # 注册服务
        registration = ServiceRegistration(
            metadata=self.test_metadata,
            service_instance=self.test_service,
            state=ServiceLifecycleState.INITIALIZING,
        )
        self.registry.register_service(registration)

        # 测试状态转换序列
        states = [
            ServiceLifecycleState.READY,
            ServiceLifecycleState.INITIALIZING,
            ServiceLifecycleState.RUNNING,
            ServiceLifecycleState.STOPPING,
            ServiceLifecycleState.STOPPED,
        ]

        for state in states:
            result = self.registry.update_service_state("test_service", state)
            assert result is True

            stored_registration = self.registry._services["test_service"]
            assert stored_registration.state == state

    def test_get_registry_statistics(self):
        """测试获取注册表统计信息"""
        # 注册不同类型和状态的服务
        services_data = [
            (ServiceType.BACKGROUND_SERVICE, ServiceLifecycleState.RUNNING),
            (ServiceType.UI_SERVICE, ServiceLifecycleState.READY),
            (ServiceType.BACKGROUND_SERVICE, ServiceLifecycleState.STOPPED),
        ]

        for i, (service_type, state) in enumerate(services_data):
            metadata = ServiceMetadata(
                service_id=f"stats_service_{i}",
                service_type=service_type,
                name=f"统计服务{i}",
                description=f"统计测试服务{i}",
                version="1.0.0",
            )

            registration = ServiceRegistration(
                metadata=metadata, service_instance=Mock(), state=state
            )

            self.registry.register_service(registration)

        # 获取统计信息
        stats = self.registry.get_registry_info()

        # 验证统计信息
        assert isinstance(stats, dict)
        assert "total_services" in stats
        assert "service_types" in stats
        assert "registry_name" in stats
        assert stats["total_services"] == 3

    def test_clear_registry(self):
        """测试清空注册表"""
        # 注册多个服务
        for i in range(3):
            metadata = ServiceMetadata(
                service_id=f"clear_service_{i}",
                service_type=ServiceType.BACKGROUND_SERVICE,
                name=f"清理服务{i}",
                description=f"清理测试服务{i}",
                version="1.0.0",
            )

            registration = ServiceRegistration(
                metadata=metadata, service_instance=Mock(), state=ServiceLifecycleState.READY
            )

            self.registry.register_service(registration)

        # 验证服务已注册
        assert len(self.registry._services) == 3

        # 清空注册表
        result = self.registry.clear_all()

        # 验证注册表被清空
        assert result is True
        assert len(self.registry._services) == 0
        assert len(self.registry._health_checkers) == 0
