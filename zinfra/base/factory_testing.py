"""Factory Testing Infrastructure - 工厂测试基础设施
提供工厂类的标准化测试基类和混入，确保工厂实现的正确性和一致性
"""
import logging
import unittest
from abc import abstractmethod
from typing import Any

from .factory_base import BaseFactory, SingletonFactory


class FactoryTestMixin:
    """工厂测试混入类"""

    @abstractmethod
    def get_factory_class(self) -> type[BaseFactory]:
        """获取要测试的工厂类"""

    @abstractmethod
    def get_test_config(self) -> dict[str, Any]:
        """获取测试配置"""


class BaseFactoryTestCase(unittest.TestCase, FactoryTestMixin):
    """工厂基础测试用例"""

    def setUp(self):
        """测试初始化"""
        super().setUp()
        self.factory_class = self.get_factory_class()
        self.test_config = self.get_test_config()
        self.logger = logging.getLogger(self.__class__.__name__)

    def test_factory_instantiation(self):
        """测试工厂实例化"""
        factory = self.factory_class(**self.test_config)
        self.assertIsNotNone(factory)
        self.assertIsInstance(factory, self.factory_class)

    def test_instance_creation(self):
        """测试实例创建"""
        factory = self.factory_class(**self.test_config)
        instance1 = factory.get_instance()
        instance2 = factory.get_instance()

        self.assertIsNotNone(instance1)
        self.assertIsNotNone(instance2)

        # 测试缓存行为
        if hasattr(factory, "_instances"):
            instance3 = factory.get_instance()
            self.assertIs(instance2, instance3)

    def test_factory_reset(self):
        """测试工厂重置"""
        factory = self.factory_class(**self.test_config)

        # 只有当工厂有reset方法时才测试
        if hasattr(factory, "reset"):
            reset_method = getattr(factory, "reset", None)
            if callable(reset_method):
                reset_method()
                instance2 = factory.get_instance()
                self.assertIsNotNone(instance2)

    def test_singleton_behavior(self):
        """测试单例行为"""
        if issubclass(self.factory_class, SingletonFactory):
            factory1 = self.factory_class(**self.test_config)
            factory2 = self.factory_class(**self.test_config)
            self.assertIs(factory1, factory2)


class TestSetupMixin:
    """测试设置混入"""

    def setup_method(self):
        """测试方法前的设置"""

    def teardown_method(self):
        """测试方法后的清理"""


class FactoryResetMixin:
    """工厂重置混入"""

    def reset_factories(self):
        """重置所有工厂状态"""
        # 实现工厂状态重置逻辑


class ConfigResetMixin:
    """配置重置混入"""

    def reset_config(self):
        """重置配置状态"""
        # 实现配置重置逻辑
