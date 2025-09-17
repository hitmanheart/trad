"""依赖注入容器测试

测试依赖注入容器的核心功能：
- 组件注册和解析
- 生命周期管理
- 循环依赖检测
- 作用域管理
- 工厂函数支持
"""

import threading
import time
from typing import Protocol
from unittest.mock import patch

import pytest

from core.di import Container, get_container, reset_container
from core.interfaces.i_dependency_container import (
    CircularDependencyError,
    DependencyResolutionError,
    LifecycleScope,
)


# 测试用接口和实现
class ITestService(Protocol):
    """测试服务接口"""

    def get_value(self) -> str: ...


class ITestRepository(Protocol):
    """测试仓储接口"""

    def save(self, data: str) -> bool: ...


class TestService:
    """测试服务实现"""

    def __init__(self, repository: ITestRepository = None):
        self.repository = repository
        self.created_at = time.time()

    def get_value(self) -> str:
        return "test_value"


class TestServiceWithRequiredDependency:
    """有必需依赖的测试服务"""

    def __init__(self, repository: ITestRepository):
        self.repository = repository
        self.created_at = time.time()

    def get_value(self) -> str:
        return "test_value_with_dependency"


class TestRepository:
    """测试仓储实现"""

    def __init__(self):
        self.created_at = time.time()

    def save(self, data: str) -> bool:
        return True


class CircularServiceA:
    """循环依赖测试服务A"""

    def __init__(self, service_b: "CircularServiceB"):
        self.service_b = service_b


class CircularServiceB:
    """循环依赖测试服务B"""

    def __init__(self, service_a: CircularServiceA):
        self.service_a = service_a


class DisposableService:
    """可释放的测试服务"""

    def __init__(self):
        self.disposed = False

    def dispose(self):
        self.disposed = True


class TestDependencyInjection:
    """依赖注入容器测试类"""

    def setup_method(self):
        """测试前设置"""
        reset_container()
        self.container = Container()

    def teardown_method(self):
        """测试后清理"""
        reset_container()

    def test_register_and_resolve_singleton(self):
        """测试单例注册和解析"""
        # 注册服务
        self.container.register(ITestService, TestService, LifecycleScope.SINGLETON)

        # 解析服务
        service1 = self.container.resolve(ITestService)
        service2 = self.container.resolve(ITestService)

        # 验证
        assert isinstance(service1, TestService)
        assert isinstance(service2, TestService)
        assert service1 is service2  # 单例模式，应该是同一个实例
        assert service1.get_value() == "test_value"

    def test_register_and_resolve_transient(self):
        """测试瞬态注册和解析"""
        # 注册服务
        self.container.register(ITestService, TestService, LifecycleScope.TRANSIENT)

        # 解析服务
        service1 = self.container.resolve(ITestService)
        service2 = self.container.resolve(ITestService)

        # 验证
        assert isinstance(service1, TestService)
        assert isinstance(service2, TestService)
        assert service1 is not service2  # 瞬态模式，应该是不同实例
        assert service1.created_at != service2.created_at

    def test_register_instance(self):
        """测试实例注册"""
        # 创建实例
        instance = TestService()

        # 注册实例
        self.container.register_instance(ITestService, instance)

        # 解析服务
        resolved = self.container.resolve(ITestService)

        # 验证
        assert resolved is instance

    def test_register_factory(self):
        """测试工厂函数注册"""

        # 注册工厂函数
        def create_service(container: Container) -> TestService:
            return TestService()

        self.container.register_factory(ITestService, create_service)

        # 解析服务
        service = self.container.resolve(ITestService)

        # 验证
        assert isinstance(service, TestService)

    def test_dependency_injection(self):
        """测试依赖注入"""
        # 注册依赖
        self.container.register(ITestRepository, TestRepository, LifecycleScope.SINGLETON)
        self.container.register(ITestService, TestService, LifecycleScope.SINGLETON)

        # 解析服务
        service = self.container.resolve(ITestService)

        # 验证依赖注入
        assert isinstance(service, TestService)
        assert isinstance(service.repository, TestRepository)

    def test_named_registration(self):
        """测试命名注册"""
        # 注册不同名称的服务
        self.container.register(ITestService, TestService, name="service1")
        self.container.register(ITestService, TestService, name="service2")

        # 解析命名服务
        service1 = self.container.resolve(ITestService, "service1")
        service2 = self.container.resolve(ITestService, "service2")

        # 验证
        assert isinstance(service1, TestService)
        assert isinstance(service2, TestService)
        assert service1 is not service2

    def test_circular_dependency_detection(self):
        """测试循环依赖检测"""
        # 注册循环依赖的服务
        self.container.register(CircularServiceA, CircularServiceA)
        self.container.register(CircularServiceB, CircularServiceB)

        # 尝试解析应该抛出循环依赖异常
        with pytest.raises(CircularDependencyError):
            self.container.resolve(CircularServiceA)

    def test_unregistered_service(self):
        """测试未注册服务的解析"""
        # 尝试解析未注册的服务
        with pytest.raises(DependencyResolutionError):
            self.container.resolve(ITestService)

    def test_try_resolve(self):
        """测试尝试解析"""
        # 尝试解析未注册的服务
        result = self.container.try_resolve(ITestService)
        assert result is None

        # 注册服务后再尝试
        self.container.register(ITestService, TestService)
        result = self.container.try_resolve(ITestService)
        assert isinstance(result, TestService)

    def test_is_registered(self):
        """测试注册检查"""
        # 检查未注册的服务
        assert not self.container.is_registered(ITestService)

        # 注册服务
        self.container.register(ITestService, TestService)

        # 检查已注册的服务
        assert self.container.is_registered(ITestService)

    def test_get_registrations(self):
        """测试获取注册信息"""
        # 注册多个服务
        self.container.register(ITestService, TestService)
        self.container.register(ITestRepository, TestRepository)

        # 获取所有注册信息
        registrations = self.container.get_registrations()
        assert len(registrations) == 2

        # 获取特定接口的注册信息
        service_registrations = self.container.get_registrations(ITestService)
        assert len(service_registrations) == 1
        assert service_registrations[0]["interface"] == "ITestService"

    def test_validate_dependencies(self):
        """测试依赖验证"""
        # 注册有未满足依赖的服务
        self.container.register(ITestService, TestServiceWithRequiredDependency)

        # 验证依赖
        errors = self.container.validate_dependencies()
        assert len(errors) > 0

        # 注册缺失的依赖
        self.container.register(ITestRepository, TestRepository)

        # 再次验证
        errors = self.container.validate_dependencies()
        assert len(errors) == 0

    def test_clear(self):
        """测试清除注册"""
        # 注册服务
        self.container.register(ITestService, TestService)
        assert self.container.is_registered(ITestService)

        # 清除注册
        self.container.clear()
        assert not self.container.is_registered(ITestService)

    def test_thread_safety(self):
        """测试线程安全"""
        results = []
        errors = []

        def register_and_resolve():
            try:
                # 在多线程中注册和解析服务
                self.container.register(ITestService, TestService, LifecycleScope.SINGLETON)
                service = self.container.resolve(ITestService)
                results.append(service)
            except Exception as e:
                errors.append(e)

        # 创建多个线程
        threads = []
        for _ in range(10):
            thread = threading.Thread(target=register_and_resolve)
            threads.append(thread)
            thread.start()

        # 等待所有线程完成
        for thread in threads:
            thread.join()

        # 验证结果
        assert len(errors) == 0
        assert len(results) == 10
        # 所有结果应该是同一个实例（单例模式）
        first_service = results[0]
        for service in results[1:]:
            assert service is first_service

    def test_dependency_scope(self):
        """测试依赖作用域"""
        # 注册作用域服务
        self.container.register(DisposableService, DisposableService, LifecycleScope.SCOPED)

        # 创建作用域
        with self.container.create_scope() as scope:
            # 在作用域内解析服务
            service1 = scope.resolve(DisposableService)
            service2 = scope.resolve(DisposableService)

            # 在同一作用域内应该是同一实例
            assert service1 is service2
            assert not service1.disposed

        # 作用域结束后，服务应该被释放
        assert service1.disposed

    def test_global_container(self):
        """测试全局容器"""
        # 获取全局容器
        global_container1 = get_container()
        global_container2 = get_container()

        # 应该是同一个实例
        assert global_container1 is global_container2

        # 重置后应该是新实例
        reset_container()
        global_container3 = get_container()
        assert global_container3 is not global_container1


class TestContainerIntegration:
    """容器集成测试"""

    def setup_method(self):
        """测试前设置"""
        reset_container()

    def teardown_method(self):
        """测试后清理"""
        reset_container()

    def test_complex_dependency_graph(self):
        """测试复杂依赖图"""
        container = get_container()

        # 注册复杂的依赖关系
        container.register(ITestRepository, TestRepository, LifecycleScope.SINGLETON)
        container.register(ITestService, TestService, LifecycleScope.TRANSIENT)

        # 解析服务
        service = container.resolve(ITestService)

        # 验证依赖关系
        assert isinstance(service, TestService)
        assert isinstance(service.repository, TestRepository)

    def test_factory_with_dependencies(self):
        """测试带依赖的工厂函数"""
        container = get_container()

        # 注册依赖
        container.register(ITestRepository, TestRepository)

        # 注册工厂函数
        def create_service_with_deps(container: Container) -> TestService:
            repo = container.resolve(ITestRepository)
            return TestService(repo)

        container.register_factory(ITestService, create_service_with_deps)

        # 解析服务
        service = container.resolve(ITestService)

        # 验证
        assert isinstance(service, TestService)
        assert isinstance(service.repository, TestRepository)

    @patch("core.di.container.logger")
    def test_error_handling(self, mock_logger):
        """测试错误处理"""
        container = Container()

        # 测试解析不存在的服务
        with pytest.raises(DependencyResolutionError):
            container.resolve(ITestService)

        # 测试循环依赖
        container.register(CircularServiceA, CircularServiceA)
        container.register(CircularServiceB, CircularServiceB)

        with pytest.raises(CircularDependencyError):
            container.resolve(CircularServiceA)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
