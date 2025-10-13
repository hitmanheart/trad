"""依赖注入容器单元测试

测试Container类的核心功能，包括服务注册、解析和生命周期管理�?"""

import pytest

from zinfra.di.container import (
    CircularDependencyError,
    Container,
    DependencyResolutionError,
    LifecycleScope,
)


class TestContainer:
    """Container测试�?""

    def setup_method(self):
        """测试前置设置"""
        # 为每个测试创建新的容器实�?        self.container = Container()

        # 清理可能存在的单例实�?        if hasattr(Container, "_instance"):
            Container._instance = None

    def teardown_method(self):
        """测试后置清理"""
        # 清理容器
        self.container.clear()

        # 清理单例实例
        if hasattr(Container, "_instance"):
            Container._instance = None

    def test_singleton_instance(self):
        """测试单例实例获取"""
        # 获取单例实例
        instance1 = Container.get_instance()
        instance2 = Container.get_instance()

        # 验证是同一个实�?        assert instance1 is instance2

        # 验证是Container类型
        assert isinstance(instance1, Container)

    def test_register_and_resolve_transient_service(self):
        """测试注册和解析瞬态服�?""

        # 定义测试服务�?        class TestService:
            def __init__(self, value="default"):
                self.value = value

        # 注册服务
        self.container.register(TestService, TestService, LifecycleScope.TRANSIENT)

        # 解析服务
        service1 = self.container.resolve(TestService)
        service2 = self.container.resolve(TestService)

        # 验证服务类型
        assert isinstance(service1, TestService)
        assert isinstance(service2, TestService)

        # 验证是不同的实例（瞬态）
        assert service1 is not service2

        # 验证默认�?        assert service1.value == "default"
        assert service2.value == "default"

    def test_register_and_resolve_singleton_service(self):
        """测试注册和解析单例服�?""

        # 定义测试服务�?        class TestService:
            def __init__(self, value="default"):
                self.value = value

        # 注册单例服务
        self.container.register(TestService, TestService, LifecycleScope.SINGLETON)

        # 解析服务
        service1 = self.container.resolve(TestService)
        service2 = self.container.resolve(TestService)

        # 验证服务类型
        assert isinstance(service1, TestService)
        assert isinstance(service2, TestService)

        # 验证是同一个实例（单例�?        assert service1 is service2

        # 验证默认�?        assert service1.value == "default"
        assert service2.value == "default"

    def test_register_and_resolve_instance(self):
        """测试注册和解析实�?""

        # 创建测试实例
        class TestService:
            def __init__(self, value="default"):
                self.value = value

        instance = TestService("test_value")

        # 注册实例
        self.container.register_instance(TestService, instance)

        # 解析服务
        service = self.container.resolve(TestService)

        # 验证是同一个实�?        assert service is instance

        # 验证�?        assert service.value == "test_value"

    def test_register_factory(self):
        """测试注册工厂方法"""

        # 创建测试实例
        class TestService:
            def __init__(self, value="default"):
                self.value = value

        # 创建工厂方法
        def factory(container):
            return TestService("factory_value")

        # 注册工厂
        self.container.register_factory(TestService, factory, LifecycleScope.TRANSIENT)

        # 解析服务
        service = self.container.resolve(TestService)

        # 验证类型和�?        assert isinstance(service, TestService)
        assert service.value == "factory_value"

    def test_is_registered(self):
        """测试服务注册检�?""

        # 定义测试服务�?        class TestService:
            pass

        # 初始状态应该是未注�?        assert not self.container.is_registered(TestService)

        # 注册服务
        self.container.register(TestService, TestService)

        # 现在应该显示为已注册
        assert self.container.is_registered(TestService)

    def test_get_registrations(self):
        """测试获取注册信息"""

        # 定义测试服务�?        class ServiceA:
            pass

        class ServiceB:
            pass

        # 注册服务
        self.container.register(ServiceA, ServiceA, LifecycleScope.SINGLETON)
        self.container.register(ServiceB, ServiceB, LifecycleScope.TRANSIENT)

        # 获取所有注册信�?        registrations = self.container.get_registrations()

        # 验证注册数量
        assert len(registrations) == 2

        # 验证注册信息内容
        interfaces = [reg["interface"] for reg in registrations]
        assert "ServiceA" in interfaces
        assert "ServiceB" in interfaces

        # 根据接口获取特定注册信息
        service_a_registrations = self.container.get_registrations(ServiceA)
        assert len(service_a_registrations) == 1
        assert service_a_registrations[0]["interface"] == "ServiceA"
        assert service_a_registrations[0]["scope"] == "singleton"

    def test_circular_dependency_detection(self):
        """测试循环依赖检�?""

        # 定义相互依赖的服务类
        class ServiceB:
            pass

        class ServiceA:
            def __init__(self, service_b: ServiceB):
                self.service_b = service_b

        class ServiceB:
            def __init__(self, service_a: ServiceA):
                self.service_a = service_a

        # 注册服务
        self.container.register(ServiceA, ServiceA)
        self.container.register(ServiceB, ServiceB)

        # 验证循环依赖检�?        with pytest.raises(CircularDependencyError):
            self.container.resolve(ServiceA)

    def test_dependency_resolution_error(self):
        """测试依赖解析错误"""

        # 定义需要依赖的服务�?        class NonExistentService:
            pass

        class ServiceA:
            def __init__(self, non_existent_service: NonExistentService):
                self.non_existent_service = non_existent_service

        # 注册服务
        self.container.register(ServiceA, ServiceA)

        # 验证依赖解析错误
        with pytest.raises(DependencyResolutionError):
            self.container.resolve(ServiceA)

    def test_clear_container(self):
        """测试清理容器"""

        # 定义测试服务�?        class TestService:
            pass

        # 注册服务
        self.container.register(TestService, TestService)

        # 验证服务已注�?        assert self.container.is_registered(TestService)

        # 清理容器
        self.container.clear()

        # 验证服务已清�?        assert not self.container.is_registered(TestService)

    def test_scope_validation(self):
        """测试作用域验�?""

        # 定义测试服务�?        class TestService:
            pass

        # 测试无效作用�?        with pytest.raises(ValueError):
            self.container.register(TestService, TestService, scope="invalid_scope")

    def test_factory_resolution(self):
        """测试工厂解析"""

        # 定义测试服务�?        class TestService:
            def __init__(self, value="default"):
                self.value = value

        # 创建工厂方法
        def factory(container):
            return TestService("factory_created")

        # 注册工厂
        self.container.register_factory(TestService, factory)

        # 解析服务
        service = self.container.resolve(TestService)

        # 验证工厂创建的服�?        assert isinstance(service, TestService)
        assert service.value == "factory_created"

    def test_instance_registration(self):
        """测试实例注册"""

        # 定义测试服务�?        class TestService:
            def __init__(self, value="default"):
                self.value = value

        # 创建实例
        instance = TestService("custom_value")

        # 注册实例
        self.container.register_instance(TestService, instance)

        # 解析服务
        service = self.container.resolve(TestService)

        # 验证是同一个实�?        assert service is instance
        assert service.value == "custom_value"

    def test_multiple_registrations(self):
        """测试多重注册"""

        # 定义测试服务�?        class TestService:
            def __init__(self, value="default"):
                self.value = value

        # 第一次注�?        self.container.register(TestService, TestService)

        # 第二次注册（应该覆盖第一次）
        self.container.register(TestService, TestService, LifecycleScope.SINGLETON, allow_override=True)

        # 解析服务
        service = self.container.resolve(TestService)

        # 验证服务类型
        assert isinstance(service, TestService)

    def test_nested_dependencies(self):
        """测试嵌套依赖"""

        # 定义嵌套依赖的服务类
        class ServiceA:
            def __init__(self):
                self.name = "ServiceA"

        class ServiceB:
            def __init__(self, service_a: ServiceA):
                self.service_a = service_a

        class ServiceC:
            def __init__(self, service_b: ServiceB):
                self.service_b = service_b

        # 注册服务
        self.container.register(ServiceA, ServiceA)
        self.container.register(ServiceB, ServiceB)
        self.container.register(ServiceC, ServiceC)

        # 解析嵌套依赖
        service_c = self.container.resolve(ServiceC)

        # 验证依赖关系
        assert isinstance(service_c, ServiceC)
        assert isinstance(service_c.service_b, ServiceB)
        assert isinstance(service_c.service_b.service_a, ServiceA)
        assert service_c.service_b.service_a.name == "ServiceA"

    def test_lifecycle_scope_behavior(self):
        """测试生命周期作用域行�?""

        # 定义测试服务�?        class TestService:
            instance_count = 0

            def __init__(self):
                TestService.instance_count += 1
                self.id = TestService.instance_count

        # 注册瞬态服�?        self.container.register(TestService, TestService, LifecycleScope.TRANSIENT)

        # 解析多次
        service1 = self.container.resolve(TestService)
        service2 = self.container.resolve(TestService)

        # 验证是不同的实例
        assert service1 is not service2
        assert service1.id != service2.id

        # 重置计数�?        TestService.instance_count = 0

        # 注册单例服务
        self.container.clear()
        self.container.register(TestService, TestService, LifecycleScope.SINGLETON)

        # 解析多次
        service1 = self.container.resolve(TestService)
        service2 = self.container.resolve(TestService)

        # 验证是同一个实�?        assert service1 is service2
        assert service1.id == service2.id

    def test_container_as_singleton(self):
        """测试容器作为单例"""

        # 获取单例实例
        instance1 = Container.get_instance()
        instance2 = Container.get_instance()

        # 验证是同一个实�?        assert instance1 is instance2

        # 验证可以注册和解析服�?        class TestService:
            pass

        instance1.register(TestService, TestService)
        service = instance2.resolve(TestService)

        # 验证服务类型
        assert isinstance(service, TestService)

    def test_error_handling(self):
        """测试错误处理"""

        # 测试未注册的服务
        class UnregisteredService:
            pass

        with pytest.raises(DependencyResolutionError):
            self.container.resolve(UnregisteredService)

        # 测试无效的工厂方�?        class TestService:
            pass

        def invalid_factory(container):
            return "not_a_service"

        # 注册无效工厂并尝试解�?        self.container.register_factory(TestService, invalid_factory)
        
        with pytest.raises(ValueError):
            self.container.resolve(TestService)

    def test_complex_dependency_scenario(self):
        """测试复杂依赖场景"""

        # 定义复杂的依赖关�?        class Database:
            def __init__(self):
                self.connected = True

        class Repository:
            def __init__(self, database: Database):
                self.database = database

        class Service:
            def __init__(self, repository: Repository):
                self.repository = repository

        class Controller:
            def __init__(self, service: Service):
                self.service = service

        # 注册所有服�?        self.container.register(Database, Database)
        self.container.register(Repository, Repository)
        self.container.register(Service, Service)
        self.container.register(Controller, Controller)

        # 解析顶层服务
        controller = self.container.resolve(Controller)

        # 验证完整的依赖链
        assert isinstance(controller, Controller)
        assert isinstance(controller.service, Service)
        assert isinstance(controller.service.repository, Repository)
        assert isinstance(controller.service.repository.database, Database)
        assert controller.service.repository.database.connected is True
