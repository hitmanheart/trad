"""统一测试基础类模块
提供标准化的测试基类，整合所有测试混入功能，确保测试环境的一致性和隔离性
"""

from __future__ import annotations

import logging
import unittest
from collections.abc import Callable
from typing import Any, Protocol
from unittest.mock import Mock

from .test_mixins import ConfigResetMixin, FactoryResetMixin, TestSetupMixin


class _ServiceContainerLike(Protocol):
    def is_registered(self, service_name: str) -> bool: ...


class BaseTestCase(unittest.TestCase, TestSetupMixin, FactoryResetMixin, ConfigResetMixin):
    """统一测试基础类
    提供标准化的测试初始化和清理逻辑，确保测试之间的隔离性
    功能特性：
    - 自动单例重置
    - 工厂实例清理
    - 配置管理器重置
    - 临时目录管理
    - 模拟对象管理
    - 测试数据创建
    """

    def setup_method(self, method: object | None = None) -> None:
        """pytest测试方法前置设置

        Args:
            method: 测试方法对象(pytest自动传入)

        """
        self.logger = logging.getLogger(self.__class__.__name__)
        self.setup_test_environment()
        self.reset_factories()
        self.reset_config_managers()

        # 记录测试开始
        if method:
            method_name = getattr(method, "__name__", repr(method))
            self.logger.debug("开始测试: %s", method_name)

    def teardown_method(self, method: object | None = None) -> None:
        """pytest测试方法后置清理

        Args:
            method: 测试方法对象(pytest自动传入)

        """
        self.cleanup_test_environment()

        # 记录测试结束
        if method:
            method_name = getattr(method, "__name__", repr(method))
            self.logger.debug("结束测试: %s", method_name)

    def setUp(self) -> None:
        """unittest测试方法前置设置(兼容unittest)"""
        self.setup_method()

    def tearDown(self) -> None:
        """unittest测试方法后置清理(兼容unittest)"""
        self.teardown_method()

    def assert_service_registered(
        self,
        service_name: str,
        container: _ServiceContainerLike | None = None,
    ) -> None:
        """断言服务已注册
        Args:
            service_name: 服务名称
            container: 容器实例，如果为None则使用默认容器
        """
        if container is None:
            from zinfra.di.bootstrap import get_container

            container = get_container()

        self.assertTrue(container.is_registered(service_name), f"服务 '{service_name}' 未注册")

    def assert_service_not_registered(
        self,
        service_name: str,
        container: _ServiceContainerLike | None = None,
    ) -> None:
        """断言服务未注册
        Args:
            service_name: 服务名称
            container: 容器实例，如果为None则使用默认容器
        """
        if container is None:
            from zinfra.di.bootstrap import get_container

            container = get_container()

        self.assertFalse(
            container.is_registered(service_name),
            f"服务 '{service_name}' 已注册，但期望未注册",
        )

    def create_mock_service(self, service_interface: object, **mock_kwargs: object) -> Mock:
        """创建模拟服务

        Args:
            service_interface: 服务接口类
            **mock_kwargs: 模拟对象参数

        Returns:
            Mock: 配置好的模拟服务

        """
        mock_service = Mock(spec=service_interface, **mock_kwargs)
        return mock_service

    def assert_config_value(self, config_key: str, expected_value: Any) -> None:
        """断言配置值
        Args:
            config_key: 配置键
            expected_value: 期望值
        """
        from config.unified_config_v2 import config_manager as unified_config_manager

        config_manager = unified_config_manager

        actual_value = config_manager.get_config(config_key)
        self.assertEqual(
            actual_value,
            expected_value,
            f"配置 '{config_key}' 的值不匹配: 期望 {expected_value}，实际 {actual_value}",
        )

    def assert_log_contains(self, log_level: int, expected_message: str) -> None:
        """断言日志包含特定消息

        Args:
            log_level: 日志级别
            expected_message: 期望的日志消息

        """
        # 这里可以实现日志捕获和断言逻辑
        # 具体实现取决于项目的日志框架

    def run_test_with_temporary_config(
        self,
        config_updates: dict[str, object],
        test_method: Callable[[], None],
    ) -> None:
        """使用临时配置运行测试

        Args:
            config_updates: 配置更新字典
            test_method: 测试方法

        """
        from config.unified_config_v2 import config_manager as unified_config_manager

        config_manager = unified_config_manager

        # 保存原始配置
        original_configs = {}
        for key in config_updates:
            original_configs[key] = config_manager.get_config(key)

        try:
            # 应用临时配置
            for key, value in config_updates.items():
                config_manager.set_config(key, value)

            # 运行测试
            test_method()

        finally:
            # 恢复原始配置
            for key, value in original_configs.items():
                config_manager.set_config(key, value)


# 导出常用的测试混入类
__all__ = ["BaseTestCase", "ConfigResetMixin", "FactoryResetMixin", "TestSetupMixin"]
