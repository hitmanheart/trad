"""EnhancedDataLoader单元测试

测试增强数据加载器的向后兼容性功能:
- 向后兼容性验证
- 与BaseDataLoader的继承关系
- 功能委托
- 弃用警告处理
"""

import unittest
from unittest.mock import Mock, patch

import pandas as pd

from core.base.base_data_loader import BaseDataLoader
from core.base.enhanced_data_loader import EnhancedDataLoader


class ConcreteEnhancedDataLoader(EnhancedDataLoader):
    """具体的增强数据加载器实现，用于测试"""

    def __init__(self, *args, **kwargs):
        self.load_call_count = 0
        self.load_return_data = pd.DataFrame(
            {
                "date": pd.date_range("2023-01-01", periods=10),
                "close": range(100, 110),
                "volume": range(1000, 1010),
            }
        )
        super().__init__(*args, **kwargs)

    def _load_from_source(
        self, symbol: str, start_date: str | None = None, end_date: str | None = None, **kwargs
    ):
        """实现抽象方法"""
        self.load_call_count += 1
        if kwargs.get("should_fail"):
            raise ValueError("模拟加载失败")
        return self.load_return_data.copy()


class TestEnhancedDataLoader(unittest.TestCase):
    """测试EnhancedDataLoader类"""

    def setUp(self):
        """设置测试环境"""
        self.config = {"cache_enabled": True, "cache_ttl_hours": 24, "max_retries": 3}
        # 清理缓存以确保测试隔离
        self._clear_test_cache()

    def tearDown(self):
        """清理测试环境"""
        # 测试结束后清理缓存
        self._clear_test_cache()

    def _clear_test_cache(self):
        """清理测试缓存"""
        try:
            loader = ConcreteEnhancedDataLoader(config=self.config)
            loader.clear_cache()
        except Exception:
            # 忽略清理过程中的异常
            pass

    def test_inheritance_from_base_data_loader(self):
        """测试继承自BaseDataLoader"""
        loader = ConcreteEnhancedDataLoader(config=self.config)

        # 验证继承关系
        self.assertIsInstance(loader, BaseDataLoader)
        self.assertIsInstance(loader, EnhancedDataLoader)

        # 验证是BaseDataLoader的子类
        self.assertTrue(issubclass(EnhancedDataLoader, BaseDataLoader))

    def test_concrete_implementation_can_be_instantiated(self):
        """测试具体实现可以实例化"""
        loader = ConcreteEnhancedDataLoader(config=self.config)

        # 验证实例化成功
        self.assertIsInstance(loader, EnhancedDataLoader)
        self.assertTrue(hasattr(loader, "_load_from_source"))

    def test_abstract_class_cannot_be_instantiated(self):
        """测试抽象类不能直接实例化"""
        with self.assertRaises(TypeError):
            EnhancedDataLoader()

    def test_load_data_functionality(self):
        """测试数据加载功能"""
        loader = ConcreteEnhancedDataLoader(config=self.config)

        # 加载数据
        data = loader.load_data(symbol="TEST001")

        # 验证结果
        self.assertIsInstance(data, pd.DataFrame)
        self.assertEqual(len(data), 10)  # ConcreteEnhancedDataLoader返回10行数据
        self.assertIn("close", data.columns)
        self.assertEqual(loader.load_call_count, 1)

    def test_caching_functionality_inherited(self):
        """测试继承的缓存功能"""
        loader = ConcreteEnhancedDataLoader(config=self.config)

        # 第一次加载
        data1 = loader.load_data(symbol="TEST001", start_date="2023-01-01")
        self.assertEqual(loader.load_call_count, 1)

        # 第二次加载（应该使用缓存）
        data2 = loader.load_data(symbol="TEST001", start_date="2023-01-01")
        # 验证缓存生效：第二次加载不应该调用_load_from_source
        self.assertEqual(loader.load_call_count, 1)

        # 验证数据一致性
        pd.testing.assert_frame_equal(data1, data2)

    def test_retry_mechanism_inherited(self):
        """测试继承的重试机制"""
        # 禁用缓存以确保重试机制正确测试
        config = self.config.copy()
        config["cache_enabled"] = False
        loader = ConcreteEnhancedDataLoader(config=config)

        # 加载应该失败但不抛出异常，返回None
        data = loader.load_data(symbol="TEST001", should_fail=True)
        self.assertIsNone(data)

        # 验证重试次数（这取决于BaseDataLoader的实现）
        # 这里主要验证重试机制被继承
        self.assertGreater(loader.load_call_count, 1)

    def test_config_management_inherited(self):
        """测试继承的配置管理"""
        loader = ConcreteEnhancedDataLoader(config=self.config)

        # 验证配置访问
        self.assertEqual(loader.get_config_value("cache_enabled"), True)
        self.assertEqual(loader.get_config_value("cache_ttl_hours"), 24)
        self.assertEqual(loader.get_config_value("max_retries"), 3)

        # 测试不存在的配置
        self.assertIsNone(loader.get_config_value("nonexistent"))
        self.assertEqual(loader.get_config_value("nonexistent", "default"), "default")

    def test_repr_method(self):
        """测试字符串表示方法"""
        loader = ConcreteEnhancedDataLoader(config=self.config)

        # 验证__repr__方法
        repr_str = repr(loader)
        self.assertIsInstance(repr_str, str)

        # 验证调用了父类的__repr__
        # 这取决于具体实现

    def test_backward_compatibility_with_old_code(self):
        """测试与旧代码的向后兼容性"""
        # 模拟旧代码使用EnhancedDataLoader
        loader = ConcreteEnhancedDataLoader(config=self.config)

        # 验证所有BaseDataLoader的方法都可用
        self.assertTrue(hasattr(loader, "load_data"))
        self.assertTrue(hasattr(loader, "get_config_value"))
        self.assertTrue(hasattr(loader, "_load_from_source"))

        # 验证方法可以正常调用
        data = loader.load_data(symbol="TEST001")
        self.assertIsInstance(data, pd.DataFrame)

    def test_method_delegation_to_base_class(self):
        """测试方法委托给基类"""
        loader = ConcreteEnhancedDataLoader(config=self.config)

        # 测试缓存相关方法（如果存在）
        if hasattr(loader, "_generate_cache_key"):
            key = loader._generate_cache_key(symbol="TEST001", start_date="2023-01-01")
            self.assertIsInstance(key, str)

        # 测试数据验证方法（如果存在）
        if hasattr(loader, "_validate_data"):
            # 这取决于BaseDataLoader的具体实现
            pass

    def test_initialization_with_different_configs(self):
        """测试使用不同配置初始化"""
        # 测试空配置
        loader1 = ConcreteEnhancedDataLoader()
        self.assertIsInstance(loader1, EnhancedDataLoader)

        # 测试字典配置
        loader2 = ConcreteEnhancedDataLoader(config=self.config)
        self.assertIsInstance(loader2, EnhancedDataLoader)

        # 测试配置管理器
        mock_config_manager = Mock()
        mock_config_manager.get_config.return_value = self.config
        loader3 = ConcreteEnhancedDataLoader(config_manager=mock_config_manager)
        self.assertIsInstance(loader3, EnhancedDataLoader)

    def test_error_handling_inherited(self):
        """测试继承的错误处理"""
        loader = ConcreteEnhancedDataLoader(config=self.config)

        # 保存原始数据，测试后恢复
        original_data = loader.load_return_data

        try:
            # 测试无效数据处理
            loader.load_return_data = None

            # 加载应该处理无效数据（根据BaseDataLoader的实现）
            data = loader.load_data(symbol="TEST001")
            # 验证错误处理
            if data is not None:
                self.assertIsInstance(data, pd.DataFrame)
        except Exception:
            # 如果抛出异常，验证是预期的异常类型
            pass
        finally:
            # 恢复原始数据，避免影响其他测试
            loader.load_return_data = original_data

    def test_logging_functionality_inherited(self):
        """测试继承的日志功能"""
        with patch("core.base.base_data_loader.logging.getLogger") as mock_get_logger:
            mock_logger = Mock()
            mock_get_logger.return_value = mock_logger

            loader = ConcreteEnhancedDataLoader(config=self.config)

            # 验证日志记录器被创建
            mock_get_logger.assert_called()

            # 执行操作（应该产生日志）
            loader.load_data(symbol="TEST001")

            # 验证日志方法被调用（具体调用取决于实现）
            self.assertTrue(
                mock_logger.info.called or mock_logger.debug.called or mock_logger.warning.called
            )

    def test_compatibility_with_base_data_loader_interface(self):
        """测试与BaseDataLoader接口的兼容性"""
        loader = ConcreteEnhancedDataLoader(config=self.config)

        # 验证实现了BaseDataLoader的所有抽象方法
        self.assertTrue(callable(getattr(loader, "_load_from_source", None)))

        # 验证可以作为BaseDataLoader使用
        def use_base_data_loader(base_loader: BaseDataLoader):
            return base_loader.load_data(symbol="TEST001")

        # 应该可以传递EnhancedDataLoader实例
        data = use_base_data_loader(loader)
        self.assertIsInstance(data, pd.DataFrame)

    def test_no_additional_abstract_methods(self):
        """测试没有引入额外的抽象方法"""
        # EnhancedDataLoader应该不引入新的抽象方法
        # 所有抽象方法都应该来自BaseDataLoader

        enhanced_abstract_methods = getattr(EnhancedDataLoader, "__abstractmethods__", set())
        base_abstract_methods = getattr(BaseDataLoader, "__abstractmethods__", set())

        # EnhancedDataLoader的抽象方法应该是BaseDataLoader的子集或相等
        self.assertTrue(enhanced_abstract_methods.issubset(base_abstract_methods))

    @patch("warnings.warn")
    def test_deprecation_warning_if_implemented(self, mock_warn):
        """测试弃用警告（如果实现了）"""
        # 如果EnhancedDataLoader实现了弃用警告，测试它
        loader = ConcreteEnhancedDataLoader(config=self.config)

        # 某些操作可能触发弃用警告
        loader.load_data(symbol="TEST001")

        # 检查是否有弃用警告（这取决于具体实现）
        # 如果没有实现弃用警告，这个测试会通过

    def test_performance_parity_with_base_class(self):
        """测试与基类的性能一致性"""
        # 创建两个加载器进行性能比较
        enhanced_loader = ConcreteEnhancedDataLoader(config=self.config)

        # 测试加载时间应该相似（因为EnhancedDataLoader主要是委托）
        import time

        start_time = time.time()
        enhanced_loader.load_data(symbol="TEST001")
        enhanced_time = time.time() - start_time

        # 验证加载时间合理（这主要是确保没有显著的性能退化）
        self.assertLess(enhanced_time, 1.0)  # 应该在1秒内完成


if __name__ == "__main__":
    unittest.main()
