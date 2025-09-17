"""ServiceContainer 单元测试

测试依赖注入容器的核心功能：
- 单例服务注册与解析
- 瞬态服务注册与解析
- 实例服务注册与解析
- 服务检查与清理
- 异常处理
"""

import unittest
from typing import Protocol

from core.di.service_container import ServiceContainer


class ITestService(Protocol):
    """测试服务接口"""

    def get_value(self) -> str: ...


class TestService:
    """测试服务实现"""

    def __init__(self, value: str = "test"):
        self.value = value

    def get_value(self) -> str:
        return self.value


class TestServiceWithDependency:
    """带依赖的测试服务"""

    def __init__(self, dependency: ITestService):
        self.dependency = dependency

    def get_combined_value(self) -> str:
        return f"combined_{self.dependency.get_value()}"


class TestServiceContainer(unittest.TestCase):
    """ServiceContainer 测试类"""

    def setUp(self):
        """测试前准备"""
        self.container = ServiceContainer()

    def tearDown(self):
        """测试后清理"""
        self.container.clear()

    def test_singleton_registration_and_resolution(self):
        """测试单例服务注册与解析"""
        # 注册单例服务
        self.container.register_singleton(ITestService, TestService)

        # 解析服务
        service1 = self.container.get(ITestService)
        service2 = self.container.get(ITestService)

        # 验证单例行为
        self.assertIsInstance(service1, TestService)
        self.assertIs(service1, service2)
        self.assertEqual(service1.get_value(), "test")

    def test_transient_registration_and_resolution(self):
        """测试瞬态服务注册与解析"""
        # 注册瞬态服务
        self.container.register_transient(ITestService, TestService)

        # 解析服务
        service1 = self.container.get(ITestService)
        service2 = self.container.get(ITestService)

        # 验证瞬态行为
        self.assertIsInstance(service1, TestService)
        self.assertIsInstance(service2, TestService)
        self.assertIsNot(service1, service2)

    def test_instance_registration_and_resolution(self):
        """测试实例服务注册与解析"""
        # 创建实例
        instance = TestService("custom_value")

        # 注册实例
        self.container.register_instance(ITestService, instance)

        # 解析服务
        resolved = self.container.get(ITestService)

        # 验证实例行为
        self.assertIs(resolved, instance)
        self.assertEqual(resolved.get_value(), "custom_value")

    def test_service_with_dependencies(self):
        """测试带依赖的服务解析"""
        # 注册依赖服务
        self.container.register_singleton(ITestService, TestService)

        # 注册带依赖的服务
        self.container.register_transient(
            TestServiceWithDependency,
            lambda container: TestServiceWithDependency(container.get(ITestService)),
        )

        # 解析服务
        service = self.container.get(TestServiceWithDependency)

        # 验证依赖注入
        self.assertIsInstance(service, TestServiceWithDependency)
        self.assertEqual(service.get_combined_value(), "combined_test")

    def test_has_service(self):
        """测试服务检查功能"""
        # 初始状态
        self.assertFalse(self.container.has(ITestService))

        # 注册后检查
        self.container.register_singleton(ITestService, TestService)
        self.assertTrue(self.container.has(ITestService))

    def test_clear_services(self):
        """测试服务清理功能"""
        # 注册服务
        self.container.register_singleton(ITestService, TestService)
        self.assertTrue(self.container.has(ITestService))

        # 清理服务
        self.container.clear()
        self.assertFalse(self.container.has(ITestService))

    def test_service_not_found_exception(self):
        """测试服务未找到异常"""
        with self.assertRaises(ValueError) as context:
            self.container.get(ITestService)

        self.assertIn("Service not registered", str(context.exception))

    def test_duplicate_registration_warning(self):
        """测试重复注册警告"""
        # 首次注册
        self.container.register_singleton(ITestService, TestService)

        # 重复注册应该覆盖
        self.container.register_singleton(ITestService, TestService)

        # 验证仍然可以解析
        service = self.container.get(ITestService)
        self.assertIsInstance(service, TestService)

    def test_factory_function_registration(self):
        """测试工厂函数注册"""

        # 使用工厂函数注册
        def create_service(container):
            return TestService("factory_created")

        self.container.register_singleton(ITestService, create_service)

        # 解析服务
        service = self.container.get(ITestService)

        # 验证工厂创建
        self.assertIsInstance(service, TestService)
        self.assertEqual(service.get_value(), "factory_created")

    def test_circular_dependency_detection(self):
        """测试循环依赖检测"""

        class ServiceA:
            def __init__(self, service_b):
                self.service_b = service_b

        class ServiceB:
            def __init__(self, service_a):
                self.service_a = service_a

        # 注册循环依赖
        self.container.register_singleton(
            ServiceA, lambda container: ServiceA(container.get(ServiceB))
        )
        self.container.register_singleton(
            ServiceB, lambda container: ServiceB(container.get(ServiceA))
        )

        # 应该抛出异常或处理循环依赖
        with self.assertRaises((RecursionError, ValueError)):
            self.container.get(ServiceA)


if __name__ == "__main__":
    unittest.main()
