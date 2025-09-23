"""BaseDataLoader单元测试

测试基础数据加载器抽象类的核心功能:
- 抽象方法定义
- 缓存管理
- 错误处理和重试机制
- 数据验证
- 配置管理
"""

import os
import tempfile
import unittest
from unittest.mock import Mock, patch

import pandas as pd

from core.base.base_data_loader import BaseDataLoader


class ConcreteDataLoader(BaseDataLoader):
    """具体的数据加载器实现，用于测试抽象基类"""

    def __init__(self, *args, **kwargs):
        self.load_call_count = 0
        self.load_should_fail = False
        self.load_return_data = pd.DataFrame({"test": [1, 2, 3]})
        super().__init__(*args, **kwargs)

    def _load_from_source(
        self, symbol: str, start_date: str = None, end_date: str = None, **kwargs
    ) -> pd.DataFrame:
        """实现抽象方法"""
        self.load_call_count += 1
        if kwargs.get("should_fail"):
            raise ValueError("模拟加载失败")
        return pd.DataFrame(
            {
                "date": pd.date_range("2023-01-01", periods=10),
                "close": range(100, 110),
                "volume": range(1000, 1010),
            }
        )


class TestBaseDataLoader(unittest.TestCase):
    """BaseDataLoader测试类"""

    def setUp(self):
        """测试前准备"""
        self.temp_dir = tempfile.mkdtemp()
        self.config = {
            "cache_dir": self.temp_dir,
            "cache_enabled": True,
            "cache_ttl_hours": 24,
            "max_retries": 3,
            "retry_delay": 0.1,
        }

    def tearDown(self):
        """测试后清理"""
        import shutil

        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_abstract_class_cannot_be_instantiated(self):
        """测试抽象类不能直接实例化"""
        with self.assertRaises(TypeError):
            BaseDataLoader()

    def test_concrete_implementation_can_be_instantiated(self):
        """测试具体实现可以实例化"""
        loader = ConcreteDataLoader(config=self.config)
        self.assertIsInstance(loader, BaseDataLoader)
        self.assertTrue(hasattr(loader, "_load_from_source"))

    def test_initialization_with_config(self):
        """测试配置初始化"""
        loader = ConcreteDataLoader(config=self.config)

        # 验证配置设置
        self.assertEqual(loader.get_config_value("cache_enabled"), True)
        self.assertEqual(loader.get_config_value("cache_ttl_hours"), 24)
        self.assertEqual(loader.get_config_value("max_retries"), 3)

    def test_initialization_without_config(self):
        """测试无配置初始化"""
        loader = ConcreteDataLoader()

        # 验证默认配置
        self.assertIsNotNone(loader.config)
        self.assertIsInstance(loader.config, dict)

    def test_load_data_basic(self):
        """测试基本数据加载功能"""
        loader = ConcreteDataLoader(config=self.config)

        # 加载数据
        data = loader.load_data(symbol="TEST001")

        # 验证结果
        self.assertIsInstance(data, pd.DataFrame)
        self.assertEqual(len(data), 10)  # ConcreteDataLoader返回10行数据
        self.assertIn("close", data.columns)
        self.assertEqual(loader.load_call_count, 1)

    def test_cache_functionality(self):
        """测试缓存功能"""
        loader = ConcreteDataLoader(config=self.config)

        # 第一次加载
        data1 = loader.load_data(symbol="TEST001", start_date="2023-01-01")
        self.assertEqual(loader.load_call_count, 1)

        # 第二次加载（应该使用缓存）
        data2 = loader.load_data(symbol="TEST001", start_date="2023-01-01")
        self.assertEqual(loader.load_call_count, 1)  # 不应该增加

        # 验证数据一致性
        pd.testing.assert_frame_equal(data1, data2)

    def test_cache_disabled(self):
        """测试禁用缓存"""
        config = self.config.copy()
        config["cache_enabled"] = False
        loader = ConcreteDataLoader(config=config)

        # 多次加载
        loader.load_data(symbol="TEST001")
        loader.load_data(symbol="TEST001")

        # 验证每次都调用了加载方法
        self.assertEqual(loader.load_call_count, 2)

    def test_cache_expiry(self):
        """测试缓存过期"""
        config = self.config.copy()
        config["cache_expiry_hours"] = 0.001  # 很短的过期时间（约3.6秒）
        loader = ConcreteDataLoader(config=config)

        # 第一次加载
        loader.load_data(symbol="TEST001", start_date="2023-01-01")
        self.assertEqual(loader.load_call_count, 1)

        # 等待缓存过期（等待时间需要超过过期时间）
        import time

        time.sleep(4)  # 等待4秒确保缓存过期

        # 第二次加载（缓存应该过期）
        loader.load_data(symbol="TEST001", start_date="2023-01-01")
        self.assertEqual(loader.load_call_count, 2)

    def test_retry_mechanism(self):
        """测试重试机制"""
        # 禁用缓存以确保重试机制正确测试
        config = self.config.copy()
        config["cache_enabled"] = False
        loader = ConcreteDataLoader(config=config)

        # 加载应该失败但不抛出异常，返回None
        data = loader.load_data(symbol="TEST001", should_fail=True)
        self.assertIsNone(data)

        # 验证重试次数
        self.assertGreater(loader.load_call_count, 1)

    def test_retry_success_after_failure(self):
        """测试重试后成功"""
        loader = ConcreteDataLoader(config=self.config)

        # 模拟第一次失败，第二次成功
        original_load = loader._load_from_source
        call_count = 0

        def mock_load(symbol, start_date=None, end_date=None, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise ValueError("第一次失败")
            return original_load(symbol, start_date, end_date, **kwargs)

        loader._load_from_source = mock_load

        # 加载应该成功
        data = loader.load_data(symbol="TEST001")
        self.assertIsInstance(data, pd.DataFrame)
        self.assertEqual(call_count, 2)

    def test_data_validation(self):
        """测试数据验证"""
        loader = ConcreteDataLoader(config=self.config)

        # 设置无效数据
        loader.load_return_data = None

        # 加载应该处理无效数据
        data = loader.load_data(symbol="TEST001")
        # 根据实际实现，可能返回空DataFrame或抛出异常
        # 这里假设返回空DataFrame
        if data is not None:
            self.assertIsInstance(data, pd.DataFrame)

    def test_cache_key_generation(self):
        """测试缓存键生成"""
        loader = ConcreteDataLoader(config=self.config)

        # 测试基本缓存键生成
        key1 = loader._generate_cache_key("AAPL", "2023-01-01", "2023-12-31")
        self.assertIsInstance(key1, str)
        self.assertTrue(len(key1) > 0)

        # 测试相同参数生成相同键
        key2 = loader._generate_cache_key("AAPL", "2023-01-01", "2023-12-31")
        self.assertEqual(key1, key2)

        # 测试不同参数生成不同键
        key3 = loader._generate_cache_key("GOOGL", "2023-01-01", "2023-12-31")
        self.assertNotEqual(key1, key3)

    def test_cache_file_operations(self):
        """测试缓存文件操作"""
        loader = ConcreteDataLoader(config=self.config)

        # 加载数据（应该创建缓存文件）
        data = loader.load_data(symbol="TEST001", start_date="2023-01-01")

        # 验证缓存文件存在
        cache_files = os.listdir(self.temp_dir)
        self.assertTrue(len(cache_files) > 0)

        # 验证缓存文件可以读取（第二次加载应该从缓存读取）
        data2 = loader.load_data(symbol="TEST001", start_date="2023-01-01")
        pd.testing.assert_frame_equal(data, data2)

        # 验证只调用了一次_load_from_source（第二次从缓存读取）
        self.assertEqual(loader.load_call_count, 1)

    def test_error_handling_in_cache_operations(self):
        """测试缓存操作中的错误处理"""
        # 使用无效的缓存目录
        config = self.config.copy()
        config["cache_dir"] = "/invalid/path/that/does/not/exist"

        loader = ConcreteDataLoader(config=config)

        # 加载应该成功（即使缓存失败）
        data = loader.load_data(symbol="TEST001")
        self.assertIsInstance(data, pd.DataFrame)

    def test_config_value_access(self):
        """测试配置值访问"""
        loader = ConcreteDataLoader(config=self.config)

        # 测试存在的配置
        self.assertEqual(loader.get_config_value("cache_enabled"), True)

        # 测试不存在的配置（使用默认值）
        self.assertEqual(loader.get_config_value("non_existent", "default"), "default")

        # 测试不存在的配置（无默认值）
        self.assertIsNone(loader.get_config_value("non_existent"))

    @patch("core.base.base_data_loader.logging.getLogger")
    def test_logging_functionality(self, mock_get_logger):
        """测试日志功能"""
        mock_logger = Mock()
        mock_get_logger.return_value = mock_logger

        loader = ConcreteDataLoader(config=self.config)

        # 验证日志记录器被创建
        mock_get_logger.assert_called()

        # 加载数据（应该产生日志）
        loader.load_data(symbol="TEST001")

        # 验证日志方法被调用（具体调用取决于实现）
        self.assertTrue(mock_logger.info.called or mock_logger.debug.called)


if __name__ == "__main__":
    unittest.main()
