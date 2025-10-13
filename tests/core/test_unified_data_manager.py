"""
UnifiedDataManager 测试用例

测试覆盖:
1. 初始化和配置管理
2. 数据加载功能（股票、基金、指数）
3. 缓存管理机制
4. 技术指标集�?5. 批量数据处理
6. 错误处理和边界情�?7. 向后兼容性接�?"""

import os
import tempfile
import unittest
from unittest.mock import Mock, patch

import pandas as pd

from zinfra.persistence.unified_data_manager import UnifiedDataManager, get_unified_data_manager


class TestUnifiedDataManager(unittest.TestCase):
    """UnifiedDataManager 核心功能测试"""

    def setUp(self):
        """测试前准�?""
        # 创建临时目录用于测试
        self.temp_dir = tempfile.mkdtemp()
        self.test_cache_dir = os.path.join(self.temp_dir, "cache")
        self.test_data_dir = os.path.join(self.temp_dir, "data")

        # Mock数据加载�?        self.mock_data_loader = Mock()
        self.mock_technical_indicators = Mock()

        # 创建测试用的DataFrame
        self.sample_stock_data = pd.DataFrame(
            {
                "open": [100.0, 101.0, 102.0],
                "high": [105.0, 106.0, 107.0],
                "low": [99.0, 100.0, 101.0],
                "close": [104.0, 105.0, 106.0],
                "volume": [1000000, 1100000, 1200000],
            },
            index=pd.date_range("2024-01-01", periods=3, freq="D"),
        )

        # 设置mock返回�?        self.mock_data_loader.load_stock_data.return_value = self.sample_stock_data

    def tearDown(self):
        """测试后清�?""
        import shutil
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir, ignore_errors=True)

    @patch("zinfra.persistence.unified_data_manager.get_technical_indicators")
    @patch("zinfra.persistence.unified_data_manager_factory.get_loader")
    @patch("zinfra.config.data_source_helper.get_preferred_data_source")
    def test_initialization_default(self, mock_get_source, mock_get_loader, mock_get_indicators):
        """测试默认初始�?""
        mock_get_source.return_value = "tushare"
        mock_get_loader.return_value = self.mock_data_loader
        mock_get_indicators.return_value = self.mock_technical_indicators

        manager = UnifiedDataManager(
            base_path=self.test_data_dir, cache_dir=self.test_cache_dir
        )

        self.assertEqual(manager.base_path, self.test_data_dir)
        self.assertEqual(manager.cache_dir, self.test_cache_dir)
        self.assertIsNotNone(manager.data_loader)
        self.assertIsNotNone(manager.technical_indicators)

    def test_initialization_with_custom_loader(self):
        """测试使用自定义加载器初始�?""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            self.assertEqual(manager.data_loader, self.mock_data_loader)

    def test_get_default_config(self):
        """测试获取默认配置"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            config = manager.get_default_config()

            # 验证默认配置包含必要的键
            expected_keys = [
                "cache_enabled",
                "cache_expiry_days",
                "cache_max_size_mb",
                "data_quality_check",
                "parallel_processing",
                "max_workers",
                "retry_attempts",
                "retry_delay",
            ]

            for key in expected_keys:
                self.assertIn(key, config)

    def test_load_stock_data_basic(self):
        """测试基本股票数据加载"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            result = manager.load_stock_data("000001", "2024-01-01", "2024-01-03")

            self.assertIsNotNone(result)
            self.assertEqual(len(result), 3)
            self.mock_data_loader.load_stock_data.assert_called_once_with(
                symbol="000001", start_date="2024-01-01", end_date="2024-01-03"
            )

    def test_load_stock_data_with_indicators(self):
        """测试加载股票数据并计算指�?""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_indicators = Mock()
            mock_indicators.calculate_indicators.return_value = self.sample_stock_data
            mock_get_indicators.return_value = mock_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            indicator_configs = [{"name": "sma", "period": 20}]
            result = manager.load_stock_data(
                "000001",
                "2024-01-01",
                "2024-01-03",
                with_indicators=True,
                indicator_configs=indicator_configs,
            )

            self.assertIsNotNone(result)
            mock_indicators.calculate_indicators.assert_called_once()

    def test_load_stock_data_with_basic_indicators(self):
        """测试使用基础指标加载股票数据"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_indicators = Mock()
            mock_indicators.calculate_indicators.return_value = self.sample_stock_data
            mock_get_indicators.return_value = mock_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            result = manager.load_stock_data("000001", "2024-01-01", "2024-01-03", indicators=["sma_20"])

            self.assertIsNotNone(result)

    def test_load_stock_data_empty_result(self):
        """测试加载空数据结�?""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            # 设置mock返回空DataFrame
            self.mock_data_loader.load_stock_data.return_value = pd.DataFrame()

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            result = manager.load_stock_data("000001", "2024-01-01", "2024-01-03")

            self.assertIsNone(result)

    def test_load_stock_data_exception_handling(self):
        """测试异常处理"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            # 设置mock抛出异常
            self.mock_data_loader.load_stock_data.side_effect = Exception("Test error")

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            result = manager.load_stock_data("000001", "2024-01-01", "2024-01-03")

            self.assertIsNone(result)

    def test_get_data_compatibility_interface(self):
        """测试向后兼容的get_data接口"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_indicators = Mock()
            mock_indicators.calculate_indicators.return_value = self.sample_stock_data
            mock_get_indicators.return_value = mock_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            result = manager.get_data("000001", "2024-01-01", "2024-01-03", indicators=["sma_20"])

            self.assertIsNotNone(result)

    def test_load_stock_pool_data_with_indicators(self):
        """测试批量加载股票池数据并计算指标"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_indicators = Mock()
            mock_indicators.calculate_batch_indicators.return_value = {
                "000001": self.sample_stock_data,
                "000002": self.sample_stock_data,
            }
            mock_get_indicators.return_value = mock_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            symbols = ["000001", "000002"]
            indicator_configs = [{"name": "sma", "period": 20}]
            result = manager.load_stock_pool_data(
                symbols,
                "2024-01-01",
                "2024-01-03",
                with_indicators=True,
                indicator_configs=indicator_configs,
            )

            self.assertEqual(len(result), 2)
            self.assertIn("000001", result)
            self.assertIn("000002", result)

    def test_load_stock_pool_data_without_indicators(self):
        """测试批量加载股票池数据不计算指标"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            symbols = ["000001", "000002"]
            result = manager.load_stock_pool_data(symbols, "2024-01-01", "2024-01-03")

            self.assertEqual(len(result), 2)

    def test_cache_management(self):
        """测试缓存管理功能"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # 测试缓存设置和获�?            test_key = "test_cache_key"
            test_data = {"test": "data"}

            manager._set_cache(test_key, test_data)
            cached_data = manager._get_cache(test_key)

            self.assertEqual(cached_data, test_data)

    def test_cache_with_none_data(self):
        """测试缓存None数据"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # 测试缓存None�?            test_key = "test_none_key"
            manager._set_cache(test_key, None)
            cached_data = manager._get_cache(test_key)

            self.assertIsNone(cached_data)

    def test_compatibility_methods(self):
        """测试向后兼容方法"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # 测试get_cache_info方法
            cache_info = manager.get_cache_info()
            self.assertIsInstance(cache_info, dict)

            # 测试clear_cache方法
            manager.clear_cache()

            # 测试preprocess_data方法
            preprocessed = manager.preprocess_data(self.sample_stock_data)
            self.assertIsNotNone(preprocessed)

    def test_get_available_indicators(self):
        """测试获取可用指标列表"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_indicators = Mock()
            mock_indicators.get_available_indicators.return_value = ["sma", "ema", "rsi"]
            mock_get_indicators.return_value = mock_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            indicators = manager.get_available_indicators()
            self.assertIn("sma", indicators)
            self.assertIn("ema", indicators)
            self.assertIn("rsi", indicators)

    def test_preprocess_data(self):
        """测试数据预处理功�?""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # 创建包含缺失值的测试数据
            test_data = self.sample_stock_data.copy()
            test_data.loc[test_data.index[1], "close"] = None

            result = manager.preprocess_data(test_data)

            # 验证预处理结�?            self.assertIsNotNone(result)
            self.assertFalse(result.isnull().any().any())

    def test_preprocess_data_empty(self):
        """测试预处理空数据"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            empty_data = pd.DataFrame()
            result = manager.preprocess_data(empty_data)

            self.assertTrue(result.empty)

    @patch("zinfra.persistence.unified_data_manager.os.path.exists")
    @patch("builtins.open")
    @patch("json.load")
    def test_load_cache_metadata(self, mock_json_load, mock_open, mock_exists):
        """测试加载缓存元数�?""
        mock_exists.return_value = True
        mock_json_load.return_value = {"test_key": {"timestamp": 1234567890, "size": 1024}}

        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            manager._load_cache_metadata()
            self.assertIn("test_key", manager.cache_metadata)

    @patch("zinfra.persistence.unified_data_manager.os.path.exists")
    def test_load_cache_metadata_file_not_exists(self, mock_exists):
        """测试缓存元数据文件不存在的情�?""
        mock_exists.return_value = False

        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            manager._load_cache_metadata()
            self.assertEqual(manager.cache_metadata, {})


class TestUnifiedDataManagerGlobalInstance(unittest.TestCase):
    """测试全局实例管理"""

    def setUp(self):
        """测试前准�?""
        # 重置模块级变�?        from zinfra.persistence import unified_data_manager_factory
        unified_data_manager_factory.reset_unified_data_manager_factory()

    def tearDown(self):
        """测试后清�?""
        # 重置模块级变�?        from zinfra.persistence import unified_data_manager_factory
        unified_data_manager_factory.reset_unified_data_manager_factory()

    @patch("zinfra.persistence.unified_data_manager.get_technical_indicators")
    @patch("zinfra.persistence.unified_data_manager_factory.get_loader")
    @patch("zinfra.config.data_source_helper.get_preferred_data_source")
    def test_get_unified_data_manager_singleton(
        self, mock_get_source, mock_get_loader, mock_get_indicators
    ):
        """测试单例模式"""
        mock_get_source.return_value = "tushare"
        mock_get_loader.return_value = Mock()
        mock_get_indicators.return_value = Mock()

        manager1 = get_unified_data_manager()
        manager2 = get_unified_data_manager()

        self.assertIs(manager1, manager2)

    @patch("zinfra.persistence.unified_data_manager.get_technical_indicators")
    @patch("zinfra.persistence.unified_data_manager_factory.get_loader")
    @patch("zinfra.config.data_source_helper.get_preferred_data_source")
    def test_get_unified_data_manager_with_kwargs(
        self, mock_get_source, mock_get_loader, mock_get_indicators
    ):
        """测试使用参数获取管理�?""
        mock_get_source.return_value = "tushare"
        mock_get_loader.return_value = Mock()
        mock_get_indicators.return_value = Mock()

        manager = get_unified_data_manager(base_path="/test/path")
        self.assertEqual(manager.base_path, "/test/path")


if __name__ == "__main__":
    unittest.main()

    def test_get_index_data_success(self):
        """测试成功获取指数数据"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # Mock Tushare loader
            with patch.object(manager, '_create_tushare_loader') as mock_create_loader:
                mock_tushare_loader = Mock()
                mock_tushare_loader.get_index_data.return_value = {
                    "000001": {
                        "basic": self.sample_stock_data,
                        "daily": self.sample_stock_data
                    }
                }
                mock_create_loader.return_value = mock_tushare_loader

                result = manager.get_index_data("000001", "2024-01-01", "2024-01-03")

                self.assertIsNotNone(result)
                self.assertIn("000001", result)

    def test_get_index_data_with_date_range(self):
        """测试使用日期范围获取指数数据"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # Mock time window config
            with patch("zinfra.persistence.unified_data_manager.TimeWindowConfigManager") as mock_config_manager:
                mock_config_manager.calculate_date_range.return_value = (
                    pd.Timestamp("2020-01-01"),
                    pd.Timestamp("2024-01-03")
                )

                # Mock Tushare loader
                with patch.object(manager, '_create_tushare_loader') as mock_create_loader:
                    mock_tushare_loader = Mock()
                    mock_tushare_loader.get_index_data.return_value = {"000001": {"basic": self.sample_stock_data}}
                    mock_create_loader.return_value = mock_tushare_loader

                    result = manager.get_index_data("000001", end_date="2024-01-03")

                    self.assertIsNotNone(result)

    def test_get_index_data_with_cache(self):
        """测试使用缓存获取指数数据"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # 设置缓存
            cache_key = "index_000001_2024-01-01_2024-01-03"
            cached_data = {"000001": {"basic": self.sample_stock_data}}
            manager._set_cache(cache_key, cached_data)

            result = manager.get_index_data("000001", "2024-01-01", "2024-01-03")

            self.assertEqual(result, cached_data)

    def test_get_index_data_empty_result(self):
        """测试获取空指数数据结�?""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # Mock Tushare loader返回空结�?            with patch.object(manager, '_create_tushare_loader') as mock_create_loader:
                mock_tushare_loader = Mock()
                mock_tushare_loader.get_index_data.return_value = {}
                mock_create_loader.return_value = mock_tushare_loader

                result = manager.get_index_data("000001", "2024-01-01", "2024-01-03")

                self.assertIsNone(result)

    def test_get_index_data_quality_check(self):
        """测试指数数据质量检�?""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # Mock Tushare loader返回包含空值的数据
            with patch.object(manager, '_create_tushare_loader') as mock_create_loader:
                mock_tushare_loader = Mock()
                bad_data = self.sample_stock_data.copy()
                bad_data.loc[bad_data.index[0], "close"] = None
                mock_tushare_loader.get_index_data.return_value = {"000001": {"basic": bad_data}}
                mock_create_loader.return_value = mock_tushare_loader

                result = manager.get_index_data("000001", "2024-01-01", "2024-01-03")

                self.assertIsNotNone(result)

    def test_get_index_data_batch_success(self):
        """测试批量获取指数数据成功"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # Mock get_index_data方法
            with patch.object(manager, 'get_index_data') as mock_get_index_data:
                mock_get_index_data.return_value = {"000001": {"basic": self.sample_stock_data}}

                symbols = ["000001", "000002"]
                result = manager.get_index_data_batch(symbols, "2024-01-01", "2024-01-03")

                self.assertEqual(len(result), 2)
                self.assertIn("000001", result)
                self.assertIn("000002", result)

    def test_get_index_data_batch_with_exception(self):
        """测试批量获取指数数据异常处理"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # Mock get_index_data方法抛出异常
            with patch.object(manager, 'get_index_data') as mock_get_index_data:
                mock_get_index_data.side_effect = Exception("Test error")

                symbols = ["000001", "000002"]
                result = manager.get_index_data_batch(symbols, "2024-01-01", "2024-01-03")

                # 应该返回空字典，因为所有请求都失败�?                self.assertEqual(result, {})

    def test_get_index_data_no_loader(self):
        """测试没有Tushare加载器的情况"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # Mock Tushare loader创建失败
            with patch.object(manager, '_create_tushare_loader') as mock_create_loader:
                mock_create_loader.return_value = None

                result = manager.get_index_data("000001", "2024-01-01", "2024-01-03")

                self.assertIsNone(result)

    def test_get_index_data_exception_handling(self):
        """测试指数数据获取异常处理"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # Mock Tushare loader抛出异常
            with patch.object(manager, '_create_tushare_loader') as mock_create_loader:
                mock_create_loader.side_effect = Exception("Test error")

                result = manager.get_index_data("000001", "2024-01-01", "2024-01-03")

                self.assertIsNone(result)

    def test_get_index_data_force_refresh(self):
        """测试强制刷新指数数据"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # 设置缓存
            cache_key = "index_000001_2024-01-01_2024-01-03"
            cached_data = {"000001": {"basic": self.sample_stock_data}}
            manager._set_cache(cache_key, cached_data)

            # Mock Tushare loader
            with patch.object(manager, '_create_tushare_loader') as mock_create_loader:
                mock_tushare_loader = Mock()
                fresh_data = {"000001": {"basic": self.sample_stock_data * 2}}  # 不同的数�?                mock_tushare_loader.get_index_data.return_value = fresh_data
                mock_create_loader.return_value = mock_tushare_loader

                result = manager.get_index_data("000001", "2024-01-01", "2024-01-03", force_refresh=True)

                self.assertEqual(result, fresh_data)

    def test_get_config_value_method(self):
        """测试获取配置值方�?""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # 测试获取存在的配置�?            cache_enabled = manager._get_config_value("cache_enabled", True)
            self.assertTrue(cache_enabled)

            # 测试获取不存在的配置值，应该返回默认�?            unknown_config = manager._get_config_value("unknown_config", "default_value")
            self.assertEqual(unknown_config, "default_value")

    def test_load_fund_data_success(self):
        """测试成功加载资金数据"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # Mock Tushare loader
            with patch.object(manager, '_create_tushare_loader') as mock_create_loader:
                mock_tushare_loader = Mock()
                mock_tushare_loader.get_fund_data.return_value = {
                    "margin": self.sample_stock_data,
                    "block_trade": self.sample_stock_data
                }
                mock_create_loader.return_value = mock_tushare_loader

                result = manager.get_fund_data("000001", "2024-01-01", "2024-01-03")

                self.assertIsNotNone(result)
                self.assertIn("margin", result)
                self.assertIn("block_trade", result)

    def test_load_fund_data_with_data_types_filter(self):
        """测试使用数据类型过滤器加载资金数�?""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # Mock Tushare loader
            with patch.object(manager, '_create_tushare_loader') as mock_create_loader:
                mock_tushare_loader = Mock()
                mock_tushare_loader.get_fund_data.return_value = {
                    "margin": self.sample_stock_data
                }
                mock_create_loader.return_value = mock_tushare_loader

                result = manager.get_fund_data("000001", "2024-01-01", "2024-01-03", data_types=["margin"])

                self.assertIsNotNone(result)
                self.assertIn("margin", result)
                self.assertNotIn("block_trade", result)

    def test_load_fund_data_empty_result(self):
        """测试加载空资金数据结�?""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # Mock Tushare loader返回空结�?            with patch.object(manager, '_create_tushare_loader') as mock_create_loader:
                mock_tushare_loader = Mock()
                mock_tushare_loader.get_fund_data.return_value = {}
                mock_create_loader.return_value = mock_tushare_loader

                result = manager.get_fund_data("000001", "2024-01-01", "2024-01-03")

                self.assertIsNone(result)

    def test_load_fund_data_exception_handling(self):
        """测试资金数据加载异常处理"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # Mock Tushare loader抛出异常
            with patch.object(manager, '_create_tushare_loader') as mock_create_loader:
                mock_create_loader.side_effect = Exception("Test error")

                result = manager.get_fund_data("000001", "2024-01-01", "2024-01-03")

                self.assertIsNone(result)

    def test_get_fund_data_with_cache(self):
        """测试使用缓存获取资金数据"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # 设置缓存
            cache_key = "fund_000001_2024-01-01_2024-01-03_None"
            cached_data = {
                "margin": self.sample_stock_data,
                "block_trade": self.sample_stock_data
            }
            manager._set_cache(cache_key, cached_data)

            result = manager.get_fund_data("000001", "2024-01-01", "2024-01-03")

            self.assertEqual(result, cached_data)

    def test_get_fund_data_with_date_range_extended(self):
        """测试使用日期范围获取资金数据（扩展版本）"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # Mock time window config和其他依�?            with (
                patch("zinfra.persistence.unified_data_manager.load_config") as mock_load_config,
                patch("zinfra.persistence.unified_data_manager.TushareConfig") as mock_config_class,
                patch("zinfra.persistence.unified_data_manager.TushareLoader") as mock_loader_class,
            ):
                mock_load_config.return_value = {"tushare": {"token": "test_token"}}
                mock_config = Mock()
                mock_config_class.return_value = mock_config
                mock_loader = Mock()
                mock_loader.get_fund_data.return_value = {"margin": self.sample_stock_data}
                mock_loader_class.return_value = mock_loader

                result = manager.get_fund_data("000001", end_date="2024-01-03")

                self.assertIsNotNone(result)

    def test_get_fund_data_with_date_range(self):
        """测试使用日期范围获取资金数据"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # Mock time window config和其他依�?            with (
                patch("zinfra.persistence.unified_data_manager.load_config") as mock_load_config,
                patch("zinfra.persistence.unified_data_manager.TushareConfig") as mock_config_class,
                patch("zinfra.persistence.unified_data_manager.TushareLoader") as mock_loader_class,
            ):
                mock_load_config.return_value = {"tushare": {"token": "test_token"}}
                mock_config = Mock()
                mock_config_class.return_value = mock_config
                mock_loader = Mock()
                mock_loader.get_fund_data.return_value = {"margin": self.sample_stock_data}
                mock_loader_class.return_value = mock_loader

                result = manager.get_fund_data("000001", end_date="2024-01-03")

                self.assertIsNotNone(result)

    def test_get_fund_data_batch(self):
        """测试批量获取资金数据"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # Mock get_fund_data方法
            with patch.object(manager, 'get_fund_data') as mock_get_fund_data:
                mock_get_fund_data.return_value = {"margin": self.sample_stock_data}

                symbols = ["000001", "000002"]
                result = manager.get_fund_data_batch(symbols, "2024-01-01", "2024-01-03")

                self.assertEqual(len(result), 2)
                self.assertIn("000001", result)
                self.assertIn("000002", result)

    def test_get_fund_data_batch_with_exception(self):
        """测试批量获取资金数据异常处理"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # Mock get_fund_data方法抛出异常
            with patch.object(manager, 'get_fund_data') as mock_get_fund_data:
                mock_get_fund_data.side_effect = Exception("Test error")

                symbols = ["000001", "000002"]
                result = manager.get_fund_data_batch(symbols, "2024-01-01", "2024-01-03")

                # 应该返回空字典，因为所有请求都失败�?                self.assertEqual(result, {})

    def test_load_fund_pool_data(self):
        """测试加载资金池数�?""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            # Mock get_fund_data_batch方法
            with patch.object(manager, 'get_fund_data_batch') as mock_get_fund_data_batch:
                mock_get_fund_data_batch.return_value = {
                    "000001": {"margin": self.sample_stock_data},
                    "000002": {"margin": self.sample_stock_data}
                }

                symbols = ["000001", "000002"]
                result = manager.load_fund_pool_data(symbols, "2024-01-01", "2024-01-03")

                self.assertEqual(len(result), 2)
                self.assertIn("000001", result)
                self.assertIn("000002", result)

    def test_save_fund_data_to_files_success(self):
        """测试成功保存资金数据到文�?""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            fund_data = {
                "000001": {
                    "margin": self.sample_stock_data,
                    "block_trade": self.sample_stock_data
                }
            }

            # Mock save_data方法
            with patch.object(manager, 'save_data') as mock_save_data:
                mock_save_data.return_value = True

                result = manager.save_fund_data_to_files(fund_data)

                self.assertTrue(result)

    def test_save_fund_data_to_files_empty_data(self):
        """测试保存空资金数据到文件"""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            result = manager.save_fund_data_to_files({})

            self.assertFalse(result)

    def test_save_fund_data_to_files_exception(self):
        """测试保存资金数据到文件异常处�?""
        with patch("zinfra.persistence.unified_data_manager.get_technical_indicators") as mock_get_indicators:
            mock_get_indicators.return_value = self.mock_technical_indicators

            manager = UnifiedDataManager(
                base_path=self.test_data_dir,
                cache_dir=self.test_cache_dir,
                data_loader=self.mock_data_loader,
            )

            fund_data = {"000001": {"margin": self.sample_stock_data}}

            # Mock save_data方法抛出异常
            with patch.object(manager, 'save_data') as mock_save_data:
                mock_save_data.side_effect = Exception("Test error")

                result = manager.save_fund_data_to_files(fund_data)

                self.assertFalse(result)
