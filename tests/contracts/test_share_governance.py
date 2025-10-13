"""Share层服务治理模块契约测�?
验证Share层服务治理工厂和服务注册表的接口一致性�?确保迁移后的服务治理机制符合预期�?"""


import pytest

from share.governance import (
    ServiceGovernanceBase,
    ServiceGovernanceFactory,
    ServiceHealthStatus,
    ServiceRegistry,
    get_global_factory,
    reset_global_factory,
)


class TestServiceHealthStatusContract:
    """ServiceHealthStatus枚举的契约测�?""

    def test_health_status_values(self):
        """测试健康状态枚举�?""
        # 验证必需的健康状态存�?        assert hasattr(ServiceHealthStatus, 'HEALTHY')
        assert hasattr(ServiceHealthStatus, 'UNHEALTHY')
        assert hasattr(ServiceHealthStatus, 'UNKNOWN')
        
        # 验证枚举值类�?        assert isinstance(ServiceHealthStatus.HEALTHY, ServiceHealthStatus)
        assert isinstance(ServiceHealthStatus.UNHEALTHY, ServiceHealthStatus)
        assert isinstance(ServiceHealthStatus.UNKNOWN, ServiceHealthStatus)


class TestServiceGovernanceBaseContract:
    """ServiceGovernanceBase基类的契约测�?""

    def test_base_class_structure(self):
        """测试基类结构"""
        # 创建测试服务�?        class TestService(ServiceGovernanceBase):
            def __init__(self, service_name: str = "test_service"):
                super().__init__(service_name)
        
        service = TestService()
        
        # 验证必需属性存�?        assert hasattr(service, 'service_name')
        assert hasattr(service, 'health_status')
        assert hasattr(service, 'start_time')
        
        # 验证必需方法存在
        assert hasattr(service, 'get_health_status')
        assert hasattr(service, 'set_health_status')
        assert hasattr(service, 'get_service_info')
        
        # 验证方法可调�?        assert callable(service.get_health_status)
        assert callable(service.set_health_status)
        assert callable(service.get_service_info)
        
    def test_health_status_management(self):
        """测试健康状态管�?""
        class TestService(ServiceGovernanceBase):
            def __init__(self):
                super().__init__("health_test_service")
        
        service = TestService()
        
        # 测试默认健康状�?        initial_status = service.get_health_status()
        assert isinstance(initial_status, ServiceHealthStatus)
        
        # 测试设置健康状�?        service.set_health_status(ServiceHealthStatus.HEALTHY)
        assert service.get_health_status() == ServiceHealthStatus.HEALTHY
        
        service.set_health_status(ServiceHealthStatus.UNHEALTHY)
        assert service.get_health_status() == ServiceHealthStatus.UNHEALTHY
        
    def test_service_info(self):
        """测试服务信息获取"""
        class TestService(ServiceGovernanceBase):
            def __init__(self):
                super().__init__("info_test_service")
        
        service = TestService()
        info = service.get_service_info()
        
        # 验证服务信息结构
        assert isinstance(info, dict)
        assert "service_name" in info
        assert "health_status" in info
        assert "start_time" in info
        
        # 验证服务信息内容
        assert info["service_name"] == "info_test_service"
        assert isinstance(info["health_status"], ServiceHealthStatus)


class TestServiceRegistryContract:
    """ServiceRegistry类的契约测试"""

    def test_registry_basic_methods(self):
        """测试注册表基本方�?""
        registry = ServiceRegistry()
        
        # 验证必需方法存在
        required_methods = [
            'register_service', 'get_service', 'unregister_service',
            'list_services', 'health_check', 'get_service_info'
        ]
        
        for method in required_methods:
            assert hasattr(registry, method)
            assert callable(getattr(registry, method))
            
    def test_service_registration(self):
        """测试服务注册功能"""
        registry = ServiceRegistry()
        
        # 创建测试服务
        class TestService(ServiceGovernanceBase):
            def __init__(self):
                super().__init__("registration_test")
        
        service = TestService()
        
        # 测试服务注册
        registry.register_service("test_service", service)
        
        # 验证服务已注�?        registered_service = registry.get_service("test_service")
        assert registered_service is service
        
        # 测试服务列表
        services = registry.list_services()
        assert "test_service" in services
        
    def test_service_unregistration(self):
        """测试服务注销功能"""
        registry = ServiceRegistry()
        
        class TestService(ServiceGovernanceBase):
            def __init__(self):
                super().__init__("unregistration_test")
        
        service = TestService()
        
        # 注册后注销
        registry.register_service("test_service", service)
        registry.unregister_service("test_service")
        
        # 验证服务已注销
        with pytest.raises(KeyError):  # 应该抛出服务未找到异�?            registry.get_service("test_service")
            
    def test_health_check(self):
        """测试健康检查功�?""
        registry = ServiceRegistry()
        
        class TestService(ServiceGovernanceBase):
            def __init__(self):
                super().__init__("health_check_test")
        
        service = TestService()
        registry.register_service("test_service", service)
        
        # 测试健康检�?        health_status = registry.health_check("test_service")
        assert isinstance(health_status, ServiceHealthStatus)


class TestServiceGovernanceFactoryContract:
    """ServiceGovernanceFactory类的契约测试"""

    def test_factory_basic_methods(self):
        """测试工厂基本方法"""
        factory = ServiceGovernanceFactory()
        
        # 验证必需方法存在
        required_methods = [
            'create_service', 'register_service', 'get_service',
            'get_registry', 'health_check_all'
        ]
        
        for method in required_methods:
            assert hasattr(factory, method)
            assert callable(getattr(factory, method))
            
    def test_service_creation(self):
        """测试服务创建功能"""
        factory = ServiceGovernanceFactory()
        
        # 定义测试服务�?        class TestService(ServiceGovernanceBase):
            def __init__(self, name: str = "created_service"):
                super().__init__(name)
        
        # 测试服务创建
        service = factory.create_service(TestService, "test_created_service")
        
        # 验证创建结果
        assert isinstance(service, TestService)
        assert isinstance(service, ServiceGovernanceBase)
        assert service.service_name == "test_created_service"
        
    def test_factory_registry_integration(self):
        """测试工厂与注册表集成"""
        factory = ServiceGovernanceFactory()
        
        # 获取注册�?        registry = factory.get_registry()
        assert isinstance(registry, ServiceRegistry)
        
        # 测试通过工厂注册服务
        class TestService(ServiceGovernanceBase):
            def __init__(self):
                super().__init__("factory_integration_test")
        
        service = TestService()
        factory.register_service("factory_test", service)
        
        # 验证可以通过工厂获取服务
        retrieved_service = factory.get_service("factory_test")
        assert retrieved_service is service
        
        # 验证可以通过注册表获取服�?        registry_service = registry.get_service("factory_test")
        assert registry_service is service


class TestGlobalFactoryContract:
    """全局工厂函数的契约测�?""

    def test_global_factory_functions(self):
        """测试全局工厂函数"""
        # 验证函数存在且可调用
        assert callable(get_global_factory)
        assert callable(reset_global_factory)
        
    def test_global_factory_singleton(self):
        """测试全局工厂单例模式"""
        # 重置全局工厂
        reset_global_factory()
        
        # 获取全局工厂实例
        factory1 = get_global_factory()
        factory2 = get_global_factory()
        
        # 验证单例模式
        assert factory1 is factory2
        assert isinstance(factory1, ServiceGovernanceFactory)
        
    def test_global_factory_reset(self):
        """测试全局工厂重置"""
        # 获取初始工厂
        factory1 = get_global_factory()
        
        # 重置工厂
        reset_global_factory()
        
        # 获取新工�?        factory2 = get_global_factory()
        
        # 验证重置效果（新实例�?        assert factory1 is not factory2
        assert isinstance(factory2, ServiceGovernanceFactory)


class TestBackwardCompatibilityGovernance:
    """服务治理向后兼容性测�?""

    def test_import_compatibility(self):
        """测试导入兼容�?""
        # 验证所有必需的类和函数都可以从share.governance导入
        from share.governance import (
            ServiceGovernanceBase,
            ServiceGovernanceFactory,
            ServiceHealthStatus,
            ServiceRegistry,
            get_global_factory,
            reset_global_factory,
        )
        
        # 验证导入的对象不为None
        assert ServiceGovernanceFactory is not None
        assert ServiceGovernanceBase is not None
        assert ServiceRegistry is not None
        assert ServiceHealthStatus is not None
        assert get_global_factory is not None
        assert reset_global_factory is not None
        
    def test_interface_stability(self):
        """测试接口稳定�?""
        # 测试ServiceGovernanceFactory接口稳定�?        factory = ServiceGovernanceFactory()
        required_factory_methods = [
            'create_service', 'register_service', 'get_service',
            'get_registry', 'health_check_all'
        ]
        
        for method in required_factory_methods:
            assert hasattr(factory, method)
            assert callable(getattr(factory, method))
            
        # 测试ServiceRegistry接口稳定�?        registry = ServiceRegistry()
        required_registry_methods = [
            'register_service', 'get_service', 'unregister_service',
            'list_services', 'health_check', 'get_service_info'
        ]
        
        for method in required_registry_methods:
            assert hasattr(registry, method)
            assert callable(getattr(registry, method))


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
