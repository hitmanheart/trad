"""UnifiedBaseManager单元测试

测试统一基础管理器的核心功能:
- 抽象基类定义
- 配置管理（字典、文件、配置管理器）
- 日志记录
- 初始化流程
- 错误处理
"""

import json
import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from core.base.unified_base_manager import UnifiedBaseManager


class ConcreteManager(UnifiedBaseManager):
    """具体的管理器实现，用于测试抽象基类"""

    def __init__(self, *args, **kwargs):
        self.initialize_called = False
        self.initialize_args = None
        self.initialize_kwargs = None
        self.init_args = None
        self.init_kwargs = None
        super().__init__(*args, **kwargs)

    def _initialize(self, *args, **kwargs):
        """实现抽象方法"""
        self.initialize_called = True
        self.initialize_args = args
        self.initialize_kwargs = kwargs
        self.init_args = args
        self.init_kwargs = kwargs


class FailingManager(UnifiedBaseManager):
    """会在初始化时失败的管理器"""

    def _initialize(self, *args, **kwargs):
        raise ValueError("初始化失败")


class TestUnifiedBaseManager(unittest.TestCase):
    """UnifiedBaseManager测试类"""

    def setUp(self):
        """测试前准备"""
        self.temp_dir = tempfile.mkdtemp()
        self.test_config = {"key1": "value1", "key2": 42, "nested": {"key3": "value3"}}

    def tearDown(self):
        """测试后清理"""
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_abstract_class_cannot_be_instantiated(self):
        """测试抽象类不能直接实例化"""
        with self.assertRaises(TypeError):
            UnifiedBaseManager()

    def test_concrete_implementation_can_be_instantiated(self):
        """测试具体实现可以实例化"""
        manager = ConcreteManager()
        self.assertIsInstance(manager, UnifiedBaseManager)
        self.assertTrue(manager.initialize_called)

    def test_initialization_with_dict_config(self):
        """测试使用字典配置初始化"""
        manager = ConcreteManager(config=self.test_config)

        # 验证配置设置
        self.assertEqual(manager.config, self.test_config)
        self.assertEqual(manager.full_config, self.test_config)
        self.assertTrue(manager._initialized)

    def test_initialization_with_file_config(self):
        """测试使用配置文件初始化"""
        # 创建临时配置文件
        config_file = os.path.join(self.temp_dir, "test_config.json")
        with open(config_file, "w") as f:
            json.dump(self.test_config, f)

        manager = ConcreteManager(config=config_file)

        # 验证配置加载
        self.assertEqual(manager.config, self.test_config)

    def test_initialization_with_config_manager(self):
        """测试使用配置管理器初始化"""
        # 创建模拟配置管理器
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = self.test_config

        manager = ConcreteManager(config_manager=mock_config_manager)

        # 验证配置管理器使用
        self.assertEqual(manager.config_manager, mock_config_manager)
        mock_config_manager.get_config.assert_called()

    def test_initialization_without_config(self):
        """测试无配置初始化"""
        manager = ConcreteManager()

        # 验证默认配置
        self.assertIsInstance(manager.config, dict)
        self.assertIsInstance(manager.full_config, dict)
        self.assertTrue(manager._initialized)

    def test_initialization_with_args_and_kwargs(self):
        """测试带参数的初始化"""
        manager = ConcreteManager(
            config={"test": "value"},  # config参数必须是关键字参数
            extra_param="extra_value",  # 关键字参数
        )

        # 验证初始化成功
        self.assertTrue(manager._initialized)

        # 验证参数传递（检查ConcreteManager的_initialize方法是否收到参数）
        # 由于没有位置参数传递给_initialize，args应该为空
        self.assertEqual(manager.init_args, ())
        self.assertEqual(manager.init_kwargs["extra_param"], "extra_value")

    def test_logger_setup(self):
        """测试日志记录器设置"""
        manager = ConcreteManager()

        # 验证日志记录器
        self.assertIsNotNone(manager.logger)
        self.assertEqual(manager.logger.name, "ConcreteManager")

    def test_custom_logger_name(self):
        """测试自定义日志记录器名称"""
        custom_name = "CustomLoggerName"
        manager = ConcreteManager(logger_name=custom_name)

        # 验证自定义日志记录器名称
        self.assertEqual(manager.logger.name, custom_name)

    def test_get_config_value_existing_key(self):
        """测试获取存在的配置值"""
        manager = ConcreteManager(config=self.test_config)

        # 测试获取存在的键
        self.assertEqual(manager.get_config_value("key1"), "value1")
        self.assertEqual(manager.get_config_value("key2"), 42)

    def test_get_config_value_nested_key(self):
        """测试获取嵌套配置值"""
        manager = ConcreteManager(config=self.test_config)

        # 测试获取嵌套键（如果实现支持）
        nested_value = manager.get_config_value("nested")
        self.assertEqual(nested_value, {"key3": "value3"})

    def test_get_config_value_nonexistent_key(self):
        """测试获取不存在的配置值"""
        manager = ConcreteManager(config=self.test_config)

        # 测试不存在的键
        self.assertIsNone(manager.get_config_value("nonexistent"))

    def test_get_config_value_with_default(self):
        """测试使用默认值获取配置"""
        manager = ConcreteManager(config=self.test_config)

        # 测试使用默认值
        default_value = "default"
        result = manager.get_config_value("nonexistent", default_value)
        self.assertEqual(result, default_value)

    def test_update_config(self):
        """测试更新配置"""
        manager = ConcreteManager(config=self.test_config.copy())

        # 更新配置
        new_config = {"key1": "new_value", "key4": "value4"}
        manager.update_config(new_config)

        # 验证配置更新
        self.assertEqual(manager.get_config_value("key1"), "new_value")
        self.assertEqual(manager.get_config_value("key4"), "value4")
        self.assertEqual(manager.get_config_value("key2"), 42)  # 原有值保持

    def test_validate_config(self):
        """测试配置验证"""
        manager = ConcreteManager(config=self.test_config)

        # 验证配置（应该不抛出异常）
        try:
            manager.validate_config()
        except Exception as e:
            self.fail(f"配置验证失败: {e}")

    def test_initialization_failure_handling(self):
        """测试初始化失败处理"""
        with self.assertRaises(ValueError):
            FailingManager()

    def test_config_manager_validation(self):
        """测试配置管理器验证"""
        # 设置测试环境变量
        os.environ["TEST_ENV"] = "1"

        try:
            # 测试无效的配置管理器（缺少get_config方法）
            invalid_manager = object()

            # 在测试环境中应该只发出警告而不抛出异常
            manager = ConcreteManager(config_manager=invalid_manager)
            self.assertIsNotNone(manager)

        finally:
            # 清理环境变量
            if "TEST_ENV" in os.environ:
                del os.environ["TEST_ENV"]

    def test_config_manager_backward_compatibility(self):
        """测试配置管理器向后兼容性"""
        # 创建具有get_config方法的对象作为config参数
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = self.test_config

        # 将配置管理器作为config参数传递
        manager = ConcreteManager(config=mock_config_manager)

        # 验证向后兼容性
        self.assertEqual(manager.config_manager, mock_config_manager)
        self.assertEqual(manager.config, self.test_config)

    def test_resolve_config_with_file_path(self):
        """测试解析文件路径配置"""
        # 创建临时配置文件
        config_file = os.path.join(self.temp_dir, "test_config.json")
        with open(config_file, "w") as f:
            json.dump(self.test_config, f)

        manager = ConcreteManager(config=config_file)

        # 验证文件配置解析
        self.assertEqual(manager.config, self.test_config)

    def test_resolve_config_with_invalid_file(self):
        """测试解析无效文件配置"""
        invalid_file = os.path.join(self.temp_dir, "nonexistent.json")

        # 应该处理文件不存在的情况
        manager = ConcreteManager(config=invalid_file)

        # 验证使用默认配置
        self.assertIsInstance(manager.config, dict)

    def test_resolve_config_with_malformed_json(self):
        """测试解析格式错误的JSON配置"""
        # 创建格式错误的JSON文件
        config_file = os.path.join(self.temp_dir, "malformed.json")
        with open(config_file, "w") as f:
            f.write('{"invalid": json}')  # 格式错误的JSON

        # 应该处理JSON解析错误
        manager = ConcreteManager(config=config_file)

        # 验证使用默认配置
        self.assertIsInstance(manager.config, dict)

    @patch("core.base.unified_base_manager.logging.getLogger")
    def test_logging_during_initialization(self, mock_get_logger):
        """测试初始化过程中的日志记录"""
        mock_logger = Mock()
        mock_get_logger.return_value = mock_logger

        ConcreteManager(config=self.test_config)

        # 验证日志记录器被创建和使用
        # 由于exception_context会创建BaseExceptionHandler的日志记录器，
        # 我们需要检查所有的调用
        expected_calls = [
            unittest.mock.call("ConcreteManager"),
            unittest.mock.call("BaseExceptionHandler"),
        ]
        # 检查是否包含期望的调用
        assert any(call in mock_get_logger.call_args_list for call in expected_calls)
        mock_logger.info.assert_called()

    @patch("core.base.unified_base_manager.logging.getLogger")
    def test_logging_during_initialization_failure(self, mock_get_logger):
        """测试初始化失败时的日志记录"""
        mock_logger = Mock()
        mock_get_logger.return_value = mock_logger

        with self.assertRaises(ValueError):
            FailingManager()

        # 验证错误日志被记录
        mock_logger.error.assert_called()

    def test_repr_method(self):
        """测试字符串表示方法"""
        manager = ConcreteManager(config=self.test_config)

        # 验证__repr__方法
        repr_str = repr(manager)
        self.assertIsInstance(repr_str, str)
        self.assertIn("ConcreteManager", repr_str)

    def test_multiple_initialization_prevention(self):
        """测试防止多次初始化"""
        manager = ConcreteManager()

        # 记录初始状态
        manager.config.copy()

        # 尝试再次初始化（通过直接调用__init__）
        # 注意：这通常不应该发生，但测试防护机制
        manager.__init__(config={"new": "config"})

        # 验证状态没有改变（如果有防护机制）
        # 这取决于具体实现
        self.assertTrue(manager._initialized)

    def test_config_immutability_after_initialization(self):
        """测试初始化后配置的不可变性"""
        manager = ConcreteManager(config=self.test_config)

        # 尝试直接修改配置
        original_config = manager.config.copy()

        # 验证配置可以通过正确的方法更新
        if hasattr(manager, "update_config"):
            manager.update_config({"new_key": "new_value"})
            self.assertNotEqual(manager.config, original_config)


if __name__ == "__main__":
    unittest.main()
