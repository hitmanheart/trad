#!/usr/bin/env python3
"""
服务注册表管理器测试

测试ServiceRegistryManager的核心功能:
1. 单例模式实现
2. 服务注册表初始化
3. 服务注册、发现和管理
4. 迁移模式支持
5. 健康检查功能
"""

import threading
from unittest.mock import Mock, patch

import pytest

from core.exceptions import ServiceRegistrationError
from core.interfaces.i_unified_service_registry import ServiceRegistration, ServiceType
from core.services.service_registry_manager import ServiceRegistryManager


class TestServiceRegistryManager:
    """服务注册表管理器测试类"""

    def setup_method(self):
        """测试前置设置"""
        # 重置单例实例
        ServiceRegistryManager._instance = None

    def teardown_method(self):
        """测试后置清理"""
        # 重置单例实例
        ServiceRegistryManager._instance = None

    def test_singleton_pattern(self):
        """测试单例模式实现"""
        # 创建两个实例
        manager1 = ServiceRegistryManager()
        manager2 = ServiceRegistryManager()

        # 验证是同一个实例
        assert manager1 is manager2
        assert id(manager1) == id(manager2)

    def test_thread_safe_singleton(self):
        """测试线程安全的单例实现"""
        instances = []

        def create_instance():
            instances.append(ServiceRegistryManager())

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
            assert instance is first_instance

    @patch("core.services.service_registry_manager.ServiceRegistryFacade")
    def test_initialize_normal_mode(self, mock_facade_class):
        """测试正常模式初始化"""
        mock_facade = Mock()
        mock_facade_class.return_value = mock_facade

        manager = ServiceRegistryManager()
        manager.initialize(migration_mode=False)

        # 验证门面被创建
        mock_facade_class.assert_called_once()
        assert manager._facade is mock_facade
        assert manager._migration_mode is False

    @patch("core.services.service_registry_manager.ServiceRegistryFacade")
    def test_initialize_migration_mode(self, mock_facade_class):
        """测试迁移模式初始化"""
        mock_facade = Mock()
        mock_facade_class.return_value = mock_facade

        manager = ServiceRegistryManager()

        with patch.object(manager, "_initialize_adapters") as mock_init_adapters:
            manager.initialize(migration_mode=True)

            # 验证迁移模式被启用
            assert manager._migration_mode is True
            mock_init_adapters.assert_called_once()

    @patch("core.services.service_registry_manager.ServiceRegistryFacade")
    def test_initialize_failure(self, mock_facade_class):
        """测试初始化失败处理"""
        mock_facade_class.side_effect = Exception("初始化失败")

        manager = ServiceRegistryManager()

        with pytest.raises(ServiceRegistrationError) as exc_info:
            manager.initialize()

        assert "Failed to initialize service registry manager" in str(exc_info.value)

    def test_multiple_initialization(self):
        """测试多次初始化"""
        manager = ServiceRegistryManager()

        with patch(
            "core.services.service_registry_manager.ServiceRegistryFacade"
        ) as mock_facade_class:
            mock_facade = Mock()
            mock_facade_class.return_value = mock_facade

            # 第一次初始化
            manager.initialize()
            first_facade = manager._facade

            # 第二次初始化
            manager.initialize()
            second_facade = manager._facade

            # 验证只初始化一次
            assert first_facade is second_facade
            assert mock_facade_class.call_count == 1

    @patch("core.services.service_registry_manager.ServiceRegistryFacade")
    def test_register_service(self, mock_facade_class):
        """测试服务注册"""
        mock_facade = Mock()
        mock_facade.register_data_service.return_value = True
        mock_facade_class.return_value = mock_facade

        manager = ServiceRegistryManager()
        manager.initialize()

        # 创建服务实例
        service_instance = Mock()

        # 注册服务
        result = manager.register_service(
            ServiceType.DATA_SERVICE, "test_service", service_instance
        )

        # 验证注册成功
        assert result is True
        mock_facade.register_data_service.assert_called_once_with("test_service", service_instance)

    @patch("core.services.service_registry_manager.ServiceRegistryFacade")
    def test_get_service(self, mock_facade_class):
        """测试服务获取"""
        mock_facade = Mock()
        mock_service = Mock()
        mock_facade.get_service.return_value = mock_service
        mock_facade_class.return_value = mock_facade

        manager = ServiceRegistryManager()
        manager.initialize()

        # 获取服务
        result = manager.get_service(ServiceType.DATA_SERVICE, "test_service")

        # 验证结果
        assert result is mock_service
        mock_facade.get_service.assert_called_once_with(ServiceType.DATA_SERVICE, "test_service")

    @patch("core.services.service_registry_manager.ServiceRegistryFacade")
    def test_list_services(self, mock_facade_class):
        """测试服务列表获取"""
        mock_facade = Mock()
        mock_services = [Mock(), Mock()]
        mock_facade.list_services.return_value = mock_services
        mock_facade_class.return_value = mock_facade

        manager = ServiceRegistryManager()
        manager.initialize()

        # 获取服务列表
        result = manager.list_services(ServiceType.DATA_SERVICE)

        # 验证结果
        assert result == mock_services
        mock_facade.list_services.assert_called_once_with(ServiceType.DATA_SERVICE)

    @patch("core.services.service_registry_manager.ServiceRegistryFacade")
    def test_unregister_service(self, mock_facade_class):
        """测试服务注销"""
        mock_facade = Mock()
        mock_facade_class.return_value = mock_facade

        manager = ServiceRegistryManager()
        manager.initialize()

        # 注销服务
        manager.unregister_service(ServiceType.DATA_SERVICE, "test_service")

        # 验证调用了门面的注销方法
        mock_facade.unregister_service.assert_called_once_with(
            ServiceType.DATA_SERVICE, "test_service"
        )

    @patch("core.services.service_registry_manager.ServiceRegistryFacade")
    def test_health_check(self, mock_facade_class):
        """测试健康检查"""
        mock_facade = Mock()
        mock_facade.perform_health_check.return_value = {"status": "healthy"}
        mock_facade_class.return_value = mock_facade

        manager = ServiceRegistryManager()
        manager.initialize()

        # 执行健康检查
        result = manager.perform_health_check()

        # 验证结果
        assert result == {"status": "healthy"}
        mock_facade.perform_health_check.assert_called_once()
        assert manager._last_health_check is not None

    def test_not_initialized_error(self):
        """测试未初始化时的错误处理"""
        manager = ServiceRegistryManager()

        # 创建服务注册信息
        registration = ServiceRegistration(
            service_type=ServiceType.DATA_SERVICE, name="test_service", instance=Mock(), metadata={}
        )

        # 尝试注册服务应该抛出异常
        with pytest.raises(ServiceRegistrationError) as exc_info:
            manager.register_service(registration)

        assert "not initialized" in str(exc_info.value).lower()

    @patch("core.services.service_registry_manager.ServiceRegistryFacade")
    def test_migration_mode_legacy_support(self, mock_facade_class):
        """测试迁移模式下的遗留支持"""
        mock_facade = Mock()
        mock_facade_class.return_value = mock_facade

        manager = ServiceRegistryManager()

        with patch.object(manager, "_initialize_adapters") as mock_init_adapters:
            manager.initialize(migration_mode=True)

            # 验证适配器被初始化
            mock_init_adapters.assert_called_once()
            assert manager._migration_mode is True

    @patch("core.services.service_registry_manager.ServiceRegistryFacade")
    def test_get_legacy_registry(self, mock_facade_class):
        """测试获取遗留注册表"""
        mock_facade = Mock()
        mock_facade_class.return_value = mock_facade

        manager = ServiceRegistryManager()
        manager.initialize(migration_mode=True)

        # 设置遗留注册表
        mock_legacy_registry = Mock()
        manager._legacy_registries["test_registry"] = mock_legacy_registry

        # 获取遗留注册表
        result = manager.get_legacy_registry("test_registry")

        # 验证结果
        assert result is mock_legacy_registry

    @patch("core.services.service_registry_manager.ServiceRegistryFacade")
    def test_adapter_management(self, mock_facade_class):
        """测试适配器管理"""
        mock_facade = Mock()
        mock_facade_class.return_value = mock_facade

        manager = ServiceRegistryManager()
        manager.initialize(migration_mode=True)

        # 设置适配器
        mock_adapter = Mock()
        manager._adapters[ServiceType.DATA_SERVICE] = mock_adapter

        # 获取适配器
        result = manager.get_adapter(ServiceType.DATA_SERVICE)

        # 验证结果
        assert result is mock_adapter

    @patch("core.services.service_registry_manager.ServiceRegistryFacade")
    def test_service_discovery_with_filters(self, mock_facade_class):
        """测试带过滤条件的服务发现"""
        mock_facade = Mock()
        mock_services = [Mock(), Mock()]
        mock_facade.discover_services.return_value = mock_services
        mock_facade_class.return_value = mock_facade

        manager = ServiceRegistryManager()
        manager.initialize()

        # 使用过滤条件发现服务
        filters = {"version": "1.0", "status": "active"}
        result = manager.discover_services(ServiceType.DATA_SERVICE, filters)

        # 验证结果
        assert result == mock_services
        mock_facade.discover_services.assert_called_once_with(ServiceType.DATA_SERVICE, filters)

    @patch("core.services.service_registry_manager.ServiceRegistryFacade")
    def test_service_status_update(self, mock_facade_class):
        """测试服务状态更新"""
        mock_facade = Mock()
        mock_facade_class.return_value = mock_facade

        manager = ServiceRegistryManager()
        manager.initialize()

        # 更新服务状态
        manager.update_service_status(ServiceType.DATA_SERVICE, "test_service", "inactive")

        # 验证调用了门面的状态更新方法
        mock_facade.update_service_status.assert_called_once_with(
            ServiceType.DATA_SERVICE, "test_service", "inactive"
        )

    @patch("core.services.service_registry_manager.ServiceRegistryFacade")
    def test_batch_operations(self, mock_facade_class):
        """测试批量操作"""
        mock_facade = Mock()
        mock_facade_class.return_value = mock_facade

        manager = ServiceRegistryManager()
        manager.initialize()

        # 批量注册服务
        registrations = [
            ServiceRegistration(
                service_type=ServiceType.DATA_SERVICE,
                name=f"service_{i}",
                instance=Mock(),
                metadata={},
            )
            for i in range(3)
        ]

        manager.batch_register_services(registrations)

        # 验证调用了门面的批量注册方法
        mock_facade.batch_register_services.assert_called_once_with(registrations)

    def test_register_service_not_initialized(self):
        """测试未初始化时注册服务"""
        manager = ServiceRegistryManager()

        with pytest.raises(ServiceRegistrationError) as exc_info:
            manager.register_service("test_service", Mock(), ServiceType.DATA_SERVICE)

        assert "Service registry manager not initialized" in str(exc_info.value)

    @patch("core.services.service_registry_manager.ServiceRegistryFacade")
    def test_register_service_success(self, mock_facade_class):
        """测试成功注册服务"""
        mock_facade = Mock()
        mock_facade.register_data_service.return_value = True
        mock_facade_class.return_value = mock_facade

        manager = ServiceRegistryManager()
        manager.initialize()

        service_instance = Mock()
        result = manager.register_service(
            ServiceType.DATA_SERVICE, "test_service", service_instance
        )

        # 验证注册成功
        assert result is True
        mock_facade.register_data_service.assert_called_once_with("test_service", service_instance)

    @patch("core.services.service_registry_manager.ServiceRegistryFacade")
    def test_register_service_failure(self, mock_facade_class):
        """测试注册服务失败"""
        mock_facade = Mock()
        mock_facade.register_data_service.side_effect = Exception("注册失败")
        mock_facade_class.return_value = mock_facade

        manager = ServiceRegistryManager()
        manager.initialize()

        service_instance = Mock()
        
        # 验证抛出异常
        with pytest.raises(ServiceRegistrationError):
            manager.register_service(
                ServiceType.DATA_SERVICE, "test_service", service_instance
            )

    @patch("core.services.service_registry_manager.ServiceRegistryFacade")
    def test_get_service_success(self, mock_facade_class):
        """测试成功获取服务"""
        mock_service = Mock()
        mock_facade = Mock()
        mock_facade.get_service.return_value = mock_service
        mock_facade_class.return_value = mock_facade

        manager = ServiceRegistryManager()
        manager.initialize()

        result = manager.get_service("test_service")

        # 验证获取成功
        assert result is mock_service
        mock_facade.get_service.assert_called_once_with("test_service")

    def test_get_service_not_initialized(self):
        """测试未初始化时获取服务"""
        manager = ServiceRegistryManager()

        with pytest.raises(ServiceRegistrationError):
            manager.get_service("test_service")

    @patch("core.services.service_registry_manager.ServiceRegistryFacade")
    def test_list_services_all(self, mock_facade_class):
        """测试列出所有服务"""
        mock_services = {"DATA": [Mock()], "UI": [Mock()]}
        mock_facade = Mock()
        mock_facade.list_all_services.return_value = mock_services
        mock_facade_class.return_value = mock_facade

        manager = ServiceRegistryManager()
        manager.initialize()

        result = manager.list_services()

        # 验证返回所有服务
        assert result == mock_services
        mock_facade.list_all_services.assert_called_once()

    @patch("core.services.service_registry_manager.ServiceRegistryFacade")
    def test_list_services_by_type(self, mock_facade_class):
        """测试按类型列出服务"""
        mock_services = {"DATA": [Mock()], "UI": [Mock()]}
        mock_facade = Mock()
        mock_facade.list_all_services.return_value = mock_services
        mock_facade_class.return_value = mock_facade

        manager = ServiceRegistryManager()
        manager.initialize()

        result = manager.list_services(ServiceType.DATA_SERVICE)

        # 验证返回指定类型服务
        assert result == mock_services["DATA"]

    def test_initialization_idempotent(self):
        """测试初始化的幂等性"""
        manager = ServiceRegistryManager()

        with patch(
            "core.services.service_registry_manager.ServiceRegistryFacade"
        ) as mock_facade_class:
            # 多次初始化
            manager.initialize()
            manager.initialize()
            manager.initialize()

            # 验证只初始化一次
            mock_facade_class.assert_called_once()

    @patch("core.services.service_registry_manager.ServiceRegistryFacade")
    def test_adapter_initialization_in_migration_mode(self, mock_facade_class):
        """测试迁移模式下适配器初始化"""
        mock_facade = Mock()
        mock_facade_class.return_value = mock_facade

        manager = ServiceRegistryManager()

        with patch.object(manager, "_initialize_adapters") as mock_init_adapters:
            manager.initialize(migration_mode=True)

            # 验证适配器被初始化
            mock_init_adapters.assert_called_once()
            assert manager._migration_mode is True

    def test_error_handling_in_service_operations(self):
        """测试服务操作中的错误处理"""
        manager = ServiceRegistryManager()

        # 测试未初始化状态下的各种操作
        operations = [
            lambda: manager.register_service("test", Mock(), ServiceType.DATA_SERVICE),
            lambda: manager.get_service("test"),
            lambda: manager.unregister_service("test"),
            lambda: manager.list_services(),
            lambda: manager.perform_health_check(),
        ]

        for operation in operations:
            with pytest.raises(ServiceRegistrationError):
                operation()
