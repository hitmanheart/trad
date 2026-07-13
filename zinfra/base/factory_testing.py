"""工厂测试模块

提供工厂类的测试工具和辅助功能，支持单元测试和集成测试。
"""

import logging
from types import TracebackType
from typing import TypeVar
from unittest.mock import MagicMock, Mock, patch

from share.exceptions.core_exceptions import FactoryError

from .factory_base import BaseFactory, FactoryRegistration

T = TypeVar("T")
JsonDict = dict[str, object]


class MockFactory(BaseFactory[T]):
    """模拟工厂类

    用于测试的模拟工厂，支持创建模拟对象和预设行为。
    """

    def __init__(
        self,
        name: str = "mock_factory",
        config: JsonDict | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        """初始化模拟工厂

        Args:
            name: 工厂名称，默认为"mock_factory"
            config: 配置字典，默认为None
            logger: 日志记录器，默认为None
        """
        super().__init__(name, config, logger)
        self._mock_instances: dict[str, Mock] = {}
        self._mock_behaviors: dict[str, dict[str, JsonDict]] = {}

    def register_mock(self, key: str, mock_class: type | None = None, **mock_kwargs: object) -> Mock:
        """注册模拟类型

        Args:
            key: 类型标识符
            mock_class: 模拟类，如果为None则创建通用Mock
            **mock_kwargs: Mock构造参数

        Returns:
            Mock: 创建的模拟对象
        """
        if mock_class is None:
            mock_instance = Mock(**mock_kwargs)
        else:
            mock_instance = Mock(spec=mock_class, **mock_kwargs)

        # 注册到工厂
        self.register(key, type(mock_instance))

        # 保存模拟实例
        self._mock_instances[key] = mock_instance

        return mock_instance

    def set_mock_behavior(
        self,
        key: str,
        method_name: str,
        return_value: object = None,
        side_effect: object | None = None,
    ) -> None:
        """设置模拟行为

        Args:
            key: 类型标识符
            method_name: 方法名称
            return_value: 返回值，默认为None
            side_effect: 副作用函数，默认为None
        """
        if key not in self._mock_instances:
            raise FactoryError(f"未找到模拟实例: {key}")

        mock_instance = self._mock_instances[key]

        # 设置方法行为
        method_mock = getattr(mock_instance, method_name)
        if return_value is not None:
            method_mock.return_value = return_value
        if side_effect is not None:
            method_mock.side_effect = side_effect

        # 保存行为配置
        if key not in self._mock_behaviors:
            self._mock_behaviors[key] = {}
        self._mock_behaviors[key][method_name] = {
            "return_value": return_value,
            "side_effect": side_effect,
        }

    def create(self, key: str, *args: object, **kwargs: object) -> T:
        """创建模拟对象实例

        Args:
            key: 类型标识符
            *args: 构造参数（忽略）
            **kwargs: 构造关键字参数（忽略）

        Returns:
            T: 模拟对象实例

        Raises:
            FactoryError: 如果创建失败
        """
        if key not in self._mock_instances:
            raise FactoryError(f"未注册的模拟类型: {key}")

        return self._mock_instances[key]

    def get_mock_instance(self, key: str) -> Mock:
        """获取模拟实例

        Args:
            key: 类型标识符

        Returns:
            Mock: 模拟实例

        Raises:
            FactoryError: 如果实例不存在
        """
        if key not in self._mock_instances:
            raise FactoryError(f"模拟实例不存在: {key}")

        return self._mock_instances[key]

    def reset_mock(self, key: str) -> None:
        """重置模拟实例

        Args:
            key: 类型标识符
        """
        if key in self._mock_instances:
            self._mock_instances[key].reset_mock()

    def reset_all_mocks(self) -> None:
        """重置所有模拟实例"""
        for mock_instance in self._mock_instances.values():
            mock_instance.reset_mock()

    def _validate_type(self, cls: type[T]) -> None:
        """验证类型

        Args:
            cls: 要验证的类型类

        Raises:
            FactoryError: 如果类型无效
        """
        # 模拟工厂接受任何类型
        pass


class TestFactoryHelper:
    """测试工厂助手

    提供工厂测试的辅助功能，包括上下文管理和断言。
    """

    def __init__(self, factory: BaseFactory[object]) -> None:
        """初始化测试助手

        Args:
            factory: 要测试的工厂实例
        """
        self.factory = factory
        self._original_registry: dict[str, FactoryRegistration[object]] = {}
        self._original_instances: dict[str, object] = {}

    def __enter__(self) -> "TestFactoryHelper":
        """进入上下文

        Returns:
            TestFactoryHelper: 自身实例
        """
        # 保存原始状态
        self._original_registry = self.factory._registry.copy()  # noqa: SLF001
        self._original_instances = self.factory._instances.copy()  # noqa: SLF001
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """退出上下文

        Args:
            exc_type: 异常类型
            exc_val: 异常值
            exc_tb: 异常追踪
        """
        # 恢复原始状态
        self.factory._registry = self._original_registry  # noqa: SLF001
        self.factory._instances = self._original_instances  # noqa: SLF001

    def assert_registered(self, key: str) -> None:
        """断言类型已注册

        Args:
            key: 类型标识符

        Raises:
            AssertionError: 如果类型未注册
        """
        if not self.factory.has_type(key):
            raise AssertionError(f"类型 {key} 未注册")

    def assert_not_registered(self, key: str) -> None:
        """断言类型未注册

        Args:
            key: 类型标识符

        Raises:
            AssertionError: 如果类型已注册
        """
        if self.factory.has_type(key):
            raise AssertionError(f"类型 {key} 已注册")

    def assert_instance_created(self, key: str) -> None:
        """断言实例已创建

        Args:
            key: 类型标识符

        Raises:
            AssertionError: 如果实例未创建
        """
        if not self.factory.has_instance(key):
            raise AssertionError(f"实例 {key} 未创建")

    def assert_instance_not_created(self, key: str) -> None:
        """断言实例未创建

        Args:
            key: 类型标识符

        Raises:
            AssertionError: 如果实例已创建
        """
        if self.factory.has_instance(key):
            raise AssertionError(f"实例 {key} 已创建")

    def assert_instance_count(self, expected_count: int) -> None:
        """断言实例数量

        Args:
            expected_count: 期望的实例数量

        Raises:
            AssertionError: 如果实例数量不匹配
        """
        actual_count = len(self.factory.list_instances())
        if actual_count != expected_count:
            raise AssertionError(f"实例数量不匹配: 期望 {expected_count}, 实际 {actual_count}")

    def assert_registered_count(self, expected_count: int) -> None:
        """断言注册类型数量

        Args:
            expected_count: 期望的注册类型数量

        Raises:
            AssertionError: 如果注册类型数量不匹配
        """
        actual_count = len(self.factory.list_registered_types())
        if actual_count != expected_count:
            raise AssertionError(f"注册类型数量不匹配: 期望 {expected_count}, 实际 {actual_count}")


class FactoryTestMixin:
    """工厂测试混入类

    为测试类提供工厂测试的通用功能。
    """

    def create_mock_factory(
        self, name: str = "test_factory", config: JsonDict | None = None
    ) -> MockFactory[object]:
        """创建模拟工厂

        Args:
            name: 工厂名称，默认为"test_factory"
            config: 配置字典，默认为None

        Returns:
            MockFactory: 模拟工厂实例
        """
        return MockFactory(name, config)

    def patch_factory_method(
        self,
        factory: BaseFactory[object],
        method_name: str,
        return_value: object = None,
        side_effect: object | None = None,
    ) -> object:
        """修补工厂方法

        Args:
            factory: 工厂实例
            method_name: 方法名称
            return_value: 返回值，默认为None
            side_effect: 副作用函数，默认为None

        Returns:
            Mock: 修补后的方法模拟
        """
        return patch.object(
            factory, method_name, return_value=return_value, side_effect=side_effect
        )

    def assert_factory_initialized(self, factory: BaseFactory[object]) -> None:
        """断言工厂已正确初始化

        Args:
            factory: 工厂实例

        Raises:
            AssertionError: 如果工厂未正确初始化
        """
        if not hasattr(factory, "_registry"):
            raise AssertionError("工厂缺少注册表")
        if not hasattr(factory, "_instances"):
            raise AssertionError("工厂缺少实例字典")
        if not hasattr(factory, "_logger"):
            raise AssertionError("工厂缺少日志记录器")
        if not hasattr(factory, "_config"):
            raise AssertionError("工厂缺少配置")

    def test_factory_registration(
        self, factory: BaseFactory[object], key: str, cls: type[object]
    ) -> None:
        """测试工厂注册功能

        Args:
            factory: 工厂实例
            key: 类型标识符
            cls: 要注册的类
        """
        # 注册类型
        factory.register(key, cls)

        # 验证注册
        if not factory.has_type(key):
            raise AssertionError("类型注册失败")
        if key not in factory.list_registered_types():
            raise AssertionError("类型未在列表中")

    def test_factory_creation(
        self, factory: BaseFactory[object], key: str, cls: type[object]
    ) -> None:
        """测试工厂创建功能

        Args:
            factory: 工厂实例
            key: 类型标识符
            cls: 要创建的类
        """
        # 注册类型
        factory.register(key, cls)

        # 创建实例
        instance = factory.create(key)

        # 验证创建
        if not isinstance(instance, cls):
            raise AssertionError("实例类型不匹配")
        if not factory.has_instance(key):
            raise AssertionError("实例未保存")

    def test_factory_singleton(
        self, factory: BaseFactory[object], key: str, cls: type[object]
    ) -> None:
        """测试工厂单例功能

        Args:
            factory: 工厂实例
            key: 类型标识符
            cls: 要测试的类
        """
        # 注册类型
        factory.register(key, cls)

        # 获取实例两次
        instance1 = factory.get_instance(key)
        instance2 = factory.get_instance(key)

        # 验证单例
        if instance1 is not instance2:
            raise AssertionError("单例模式失败")

    def test_factory_error_handling(self, factory: BaseFactory[object]) -> None:
        """测试工厂错误处理

        Args:
            factory: 工厂实例
        """
        # 测试未注册类型创建
        try:
            factory.create("nonexistent")
            raise AssertionError("应该抛出FactoryError")
        except FactoryError:
            pass  # 期望的异常

        # 测试未注册类型获取实例
        try:
            factory.get_instance("nonexistent", create_if_not_exists=False)
            raise AssertionError("应该返回None")
        except FactoryError:
            pass  # 期望的异常


def create_factory_test_suite(factory_class: type[BaseFactory[object]]) -> JsonDict:
    """创建工厂测试套件

    Args:
        factory_class: 工厂类

    Returns:
        JsonDict: 测试套件配置
    """
    return {
        "factory_class": factory_class,
        "test_cases": [
            "test_initialization",
            "test_registration",
            "test_creation",
            "test_singleton",
            "test_error_handling",
            "test_configuration",
            "test_logging",
        ],
        "mock_classes": [Mock, MagicMock],
        "helper_class": TestFactoryHelper,
    }


# Backward compatibility alias
BaseFactoryTestCase = FactoryTestMixin
