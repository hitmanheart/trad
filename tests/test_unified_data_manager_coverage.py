"""补充unified_data_manager.py覆盖率的测试用例"""

from unittest.mock import Mock, patch

import pandas as pd
import pytest

from core.unified_data_manager import EnhancedDataManager


class TestEnhancedDataManagerCoverage:
    """补充EnhancedDataManager覆盖率的测试类"""

    @pytest.fixture
    def data_manager(self):
        """创建测试用的数据管理器实例"""
        return EnhancedDataManager()

    def test_set_data_loader(self, data_manager):
        """测试设置数据加载器方法"""
        mock_loader = Mock()
        data_manager.set_data_loader(mock_loader)
        assert data_manager.data_loader == mock_loader

    def test_get_source_priority(self, data_manager):
        """测试获取数据源优先级方法"""
        priority = data_manager.get_source_priority()
        assert priority == ["unified_source"]

    def test_get_loader(self, data_manager):
        """测试获取数据加载器方法"""
        loader = data_manager.get_loader()
        assert loader == data_manager.data_loader

    def test_load_stock_data_with_indicators(self, data_manager):
        """测试加载股票数据并添加技术指标"""
        with patch.object(data_manager, "data_loader") as mock_loader:
            # 模拟股票数据
            mock_data = pd.DataFrame(
                {
                    "date": ["2023-01-01", "2023-01-02"],
                    "open": [100.0, 101.0],
                    "high": [102.0, 103.0],
                    "low": [99.0, 100.0],
                    "close": [101.0, 102.0],
                    "volume": [1000, 1100],
                }
            )
            mock_loader.load_stock_data.return_value = mock_data

            # 模拟技术指标管理器
            with patch.object(data_manager, "technical_indicators") as mock_indicators:
                mock_indicators.add_basic_indicators.return_value = mock_data

                result = data_manager.load_stock_data(
                    symbol="000001",
                    start_date="2023-01-01",
                    end_date="2023-01-02",
                    with_indicators=True,
                )

                assert result is not None
                mock_indicators.add_basic_indicators.assert_called_once()

    def test_load_stock_data_with_custom_indicators(self, data_manager):
        """测试加载股票数据并添加自定义技术指标"""
        with patch.object(data_manager, "data_loader") as mock_loader:
            # 模拟股票数据
            mock_data = pd.DataFrame(
                {"date": ["2023-01-01", "2023-01-02"], "close": [101.0, 102.0]}
            )
            mock_loader.load_stock_data.return_value = mock_data

            # 模拟技术指标管理器
            with patch.object(data_manager, "technical_indicators") as mock_indicators:
                mock_indicators.calculate_indicators.return_value = mock_data

                indicator_configs = [{"name": "sma", "period": 5}]
                result = data_manager.load_stock_data(
                    symbol="000001",
                    start_date="2023-01-01",
                    end_date="2023-01-02",
                    with_indicators=True,
                    indicator_configs=indicator_configs,
                )

                assert result is not None
                # 验证calculate_indicators被调用，但不直接比较DataFrame
                mock_indicators.calculate_indicators.assert_called_once()
                call_args = mock_indicators.calculate_indicators.call_args
                assert call_args[0][1] == indicator_configs  # indicator_configs
                assert call_args[0][2] == "000001"  # symbol
                assert call_args[0][3] == True  # use_cache

    def test_load_stock_data_exception_handling(self, data_manager):
        """测试加载股票数据异常处理"""
        with patch.object(data_manager, "data_loader") as mock_loader:
            mock_loader.load_stock_data.side_effect = Exception("数据加载失败")

            result = data_manager.load_stock_data(
                symbol="000001", start_date="2023-01-01", end_date="2023-01-02"
            )

            assert result is None

    def test_load_stock_data_empty_data(self, data_manager):
        """测试加载空股票数据"""
        with patch.object(data_manager, "data_loader") as mock_loader:
            mock_loader.load_stock_data.return_value = pd.DataFrame()

            result = data_manager.load_stock_data(
                symbol="000001", start_date="2023-01-01", end_date="2023-01-02"
            )

            assert result is None

    def test_load_stock_pool_data_with_indicators(self, data_manager):
        """测试批量加载股票数据并添加技术指标"""
        with patch.object(data_manager, "technical_indicators") as mock_indicators:
            mock_result = {
                "000001": pd.DataFrame({"close": [100]}),
                "000002": pd.DataFrame({"close": [200]}),
            }
            mock_indicators.calculate_batch_indicators.return_value = mock_result

            indicator_configs = [{"name": "sma", "period": 5}]
            result = data_manager.load_stock_pool_data(
                symbols=["000001", "000002"],
                start_date="2023-01-01",
                end_date="2023-01-02",
                with_indicators=True,
                indicator_configs=indicator_configs,
            )

            assert result == mock_result
            mock_indicators.calculate_batch_indicators.assert_called_once()

    def test_load_stock_pool_data_traditional_way(self, data_manager):
        """测试批量加载股票数据传统方式"""
        with patch.object(data_manager, "load_stock_data") as mock_load:
            mock_data = pd.DataFrame({"close": [100]})
            mock_load.return_value = mock_data

            result = data_manager.load_stock_pool_data(
                symbols=["000001", "000002"],
                start_date="2023-01-01",
                end_date="2023-01-02",
                with_indicators=False,
            )

            assert len(result) == 2
            assert "000001" in result
            assert "000002" in result
            assert mock_load.call_count == 2

    def test_load_fund_data_with_data_types_filter(self, data_manager):
        """测试加载资金数据并过滤数据类型"""
        with patch.object(data_manager, "get_fund_data") as mock_get_fund:
            mock_fund_data = {
                "margin": pd.DataFrame({"balance": [1000]}),
                "lending": pd.DataFrame({"balance": [2000]}),
                "other": pd.DataFrame({"balance": [3000]}),
            }
            mock_get_fund.return_value = mock_fund_data

            result = data_manager.load_fund_data(
                symbol="000001",
                start_date="2023-01-01",
                end_date="2023-01-02",
                data_types=["margin", "lending"],
            )

            assert len(result) == 2
            assert "margin" in result
            assert "lending" in result
            assert "other" not in result

    def test_load_fund_data_no_matching_types(self, data_manager):
        """测试加载资金数据但没有匹配的数据类型"""
        with patch.object(data_manager, "get_fund_data") as mock_get_fund:
            mock_fund_data = {"margin": pd.DataFrame({"balance": [1000]})}
            mock_get_fund.return_value = mock_fund_data

            result = data_manager.load_fund_data(
                symbol="000001",
                start_date="2023-01-01",
                end_date="2023-01-02",
                data_types=["lending", "other"],
            )

            assert result is None

    def test_load_fund_data_exception_handling(self, data_manager):
        """测试加载资金数据异常处理"""
        with patch.object(data_manager, "get_fund_data") as mock_get_fund:
            mock_get_fund.side_effect = Exception("资金数据加载失败")

            result = data_manager.load_fund_data(
                symbol="000001", start_date="2023-01-01", end_date="2023-01-02"
            )

            assert result is None

    def test_preprocess_data_empty_dataframe(self, data_manager):
        """测试数据预处理 - 空DataFrame"""
        empty_df = pd.DataFrame()
        result = data_manager._preprocess_data(empty_df)
        assert result.empty

    def test_preprocess_data_with_date_column(self, data_manager):
        """测试数据预处理 - 包含date列"""
        data = pd.DataFrame(
            {
                "date": ["2023-01-01", "2023-01-02", "2023-01-03"],
                "close": [100, 101, 102],
                "volume": [1000, 1100, 1200],
            }
        )

        result = data_manager._preprocess_data(data)

        # 验证索引是日期类型
        assert pd.api.types.is_datetime64_any_dtype(result.index)
        # 验证数据已排序
        assert result.index.is_monotonic_increasing
        # 验证没有缺失值
        assert not result.isnull().any().any()

    def test_preprocess_data_with_missing_values(self, data_manager):
        """测试数据预处理 - 包含缺失值"""
        import numpy as np

        dates = pd.date_range("2023-01-01", periods=5)
        data = pd.DataFrame(
            {"close": [100, np.nan, 102, np.nan, 104], "volume": [1000, 1100, np.nan, 1300, 1400]},
            index=dates,
        )

        result = data_manager._preprocess_data(data)

        # 验证缺失值被填充
        assert not result.isnull().any().any()
        # 验证数据已排序
        assert result.index.is_monotonic_increasing

    def test_preprocess_data_no_date_column_or_index(self, data_manager):
        """测试数据预处理 - 无date列且索引非日期类型"""
        data = pd.DataFrame({"close": [100, 101, 102], "volume": [1000, 1100, 1200]})

        with patch("builtins.print") as mock_print:
            result = data_manager._preprocess_data(data)

            # 应该打印警告信息
            mock_print.assert_called_once_with("警告：数据没有date列且索引不是日期类型")
            # 应该返回原始数据
            pd.testing.assert_frame_equal(result, data)

    def test_get_stock_basic_success(self, data_manager):
        """测试获取股票基本信息 - 成功"""
        mock_stock_basic = pd.DataFrame(
            {
                "ts_code": ["000001.SZ", "000002.SZ"],
                "symbol": ["000001", "000002"],
                "name": ["平安银行", "万科A"],
            }
        )

        with patch("trad_data.sources.tushare.tushare_loader.TushareLoader") as mock_loader_class:
            mock_loader = Mock()
            mock_loader.load_stock_basic.return_value = mock_stock_basic
            mock_loader_class.return_value = mock_loader

            with patch(
                "trad_data.sources.tushare.tushare_config.TushareConfig.from_unified_config"
            ) as mock_config:
                mock_config.return_value = Mock()

                result = data_manager.get_stock_basic()

                assert result is not None
                assert len(result) == 2
                assert "ts_code" in result.columns

    def test_get_stock_basic_no_data_loader(self, data_manager):
        """测试获取股票基本信息 - 无DataLoader"""
        data_manager.data_loader = None

        result = data_manager.get_stock_basic()

        assert result is None

    def test_get_stock_basic_import_error(self, data_manager):
        """测试获取股票基本信息 - 导入错误"""
        with patch(
            "trad_data.sources.tushare.tushare_loader.TushareLoader",
            side_effect=ImportError("Module not found"),
        ):
            result = data_manager.get_stock_basic()

            assert result is None

    def test_save_stock_data_success(self, data_manager):
        """测试保存股票数据 - 成功"""
        data = pd.DataFrame({"close": [100, 101, 102], "volume": [1000, 1100, 1200]})

        result = data_manager.save_stock_data("000001", data)

        assert result is True

    def test_save_news_data_success(self, data_manager):
        """测试保存新闻数据 - 成功"""
        data = pd.DataFrame(
            {
                "title": ["新闻1", "新闻2"],
                "content": ["内容1", "内容2"],
                "date": ["2024-01-01", "2024-01-02"],
                "source": ["来源1", "来源2"],
            }
        )

        result = data_manager.save_news_data(data)

        assert result is True

    def test_save_policy_data_success(self, data_manager):
        """测试保存政策数据 - 成功"""
        data = pd.DataFrame({"policy": ["政策1", "政策2"], "description": ["描述1", "描述2"]})

        result = data_manager.save_policy_data(data)

        assert result is True

    @pytest.fixture
    def enhanced_data_manager(self):
        """创建测试用的增强数据管理器实例"""
        return EnhancedDataManager()

    def test_get_data_summary_with_files(self, enhanced_data_manager):
        """测试获取数据摘要 - 有文件"""
        # 模拟文件系统结构
        with patch("os.walk") as mock_walk:
            mock_walk.return_value = [
                ("/base/raw/stock", [], ["000001.csv", "000002.csv"]),
                ("/base/processed/index", [], ["000300.csv"]),
                ("/base/raw/fund", [], []),
            ]

            with patch("pathlib.Path") as mock_path:
                mock_base = Mock()
                mock_path.return_value = mock_base

                # 模拟relative_to方法
                def mock_relative_to(base):
                    if "/raw/stock" in str(mock_walk.return_value[0][0]):
                        mock_rel = Mock()
                        mock_rel.parts = ("raw", "stock")
                        return mock_rel
                    elif "/processed/index" in str(mock_walk.return_value[1][0]):
                        mock_rel = Mock()
                        mock_rel.parts = ("processed", "index")
                        return mock_rel
                    elif "/raw/fund" in str(mock_walk.return_value[2][0]):
                        mock_rel = Mock()
                        mock_rel.parts = ("raw", "fund")
                        return mock_rel

                # 设置Path的行为
                mock_path_instance = Mock()
                mock_path_instance.relative_to = mock_relative_to
                mock_path.return_value = mock_path_instance

                result = enhanced_data_manager.get_data_summary()

                assert isinstance(result, dict)

    def test_get_symbol_from_path_string(self, enhanced_data_manager):
        """测试从路径提取股票代码 - 字符串路径"""
        file_path = "/data/000001_2023-01-01_2023-12-31.csv"

        result = enhanced_data_manager.get_symbol_from_path(file_path)

        assert result == "000001"

    def test_get_symbol_from_path_path_object(self, enhanced_data_manager):
        """测试从路径提取股票代码 - Path对象"""
        from pathlib import Path

        file_path = Path("/data/SH600000_daily.csv")

        result = enhanced_data_manager.get_symbol_from_path(file_path)

        assert result == "SH600000"

    def test_get_symbol_from_path_no_underscore(self, enhanced_data_manager):
        """测试从路径提取股票代码 - 无下划线"""
        from pathlib import Path

        file_path = Path("/data/000001.csv")

        result = enhanced_data_manager.get_symbol_from_path(file_path)

        assert result == "000001"

    def test_validate_data_consistency(self, enhanced_data_manager):
        """测试验证数据一致性"""
        result = enhanced_data_manager.validate_data_consistency()

        assert isinstance(result, dict)
        assert "inconsistent_files" in result
        assert isinstance(result["inconsistent_files"], list)

    def test_archive_old_data_success(self, enhanced_data_manager):
        """测试归档旧数据 - 成功"""
        result = enhanced_data_manager.archive_old_data(days_threshold=365)

        assert result is True

    def test_archive_old_data_custom_threshold(self, enhanced_data_manager):
        """测试归档旧数据 - 自定义阈值"""
        result = enhanced_data_manager.archive_old_data(days_threshold=180)

        assert result is True

    def test_get_backtest_data_with_cache(self, enhanced_data_manager):
        """测试获取回测数据 - 使用缓存"""
        # 模拟缓存文件存在
        with patch("os.path.exists", return_value=True):
            with patch("os.path.join", return_value="/cache/test_cache.csv"):
                # 模拟git hash匹配
                enhanced_data_manager.cache_metadata = {
                    "test_2023-01-01_2023-12-31": {"git_commit_hash": "abc123"}
                }

                with patch("core.unified_data_manager.get_git_commit_hash", return_value="abc123"):
                    with patch("pandas.read_csv") as mock_read_csv:
                        mock_data = pd.DataFrame(
                            {"close": [100, 101, 102], "volume": [1000, 1100, 1200]}
                        )
                        mock_read_csv.return_value = mock_data

                        result = enhanced_data_manager.get_backtest_data(
                            symbol="test", start_date="2023-01-01", end_date="2023-12-31"
                        )

                        assert result is not None
                        assert len(result) == 3

    def test_preprocess_backtest_data_empty(self, enhanced_data_manager):
        """测试回测数据预处理 - 空DataFrame"""
        empty_df = pd.DataFrame()
        result = enhanced_data_manager._preprocess_backtest_data(empty_df)
        assert result.empty

    def test_preprocess_backtest_data_with_close_column(self, enhanced_data_manager):
        """测试回测数据预处理 - 包含close列"""
        dates = pd.date_range("2023-01-01", periods=30)
        data = pd.DataFrame(
            {"close": [100 + i for i in range(30)], "volume": [1000 + i * 10 for i in range(30)]},
            index=dates,
        )

        result = enhanced_data_manager._preprocess_backtest_data(data)

        # 验证技术指标被计算
        assert "returns" in result.columns
        assert "volatility" in result.columns
        assert "ma5" in result.columns
        assert "ma10" in result.columns
        assert "ma20" in result.columns
        assert "ma60" in result.columns
        assert "ema12" in result.columns
        assert "ema26" in result.columns
        assert "dif" in result.columns
        assert "dea" in result.columns
        assert "macd" in result.columns

    def test_preprocess_backtest_data_with_date_column(self, enhanced_data_manager):
        """测试回测数据预处理 - 包含date列"""
        data = pd.DataFrame(
            {
                "date": pd.date_range("2023-01-01", periods=30),
                "close": [100 + i for i in range(30)],
                "volume": [1000 + i * 10 for i in range(30)],
            }
        )

        result = enhanced_data_manager._preprocess_backtest_data(data)

        # 验证索引是日期类型
        assert pd.api.types.is_datetime64_any_dtype(result.index)
        # 验证技术指标被计算
        assert "returns" in result.columns
        assert "ma5" in result.columns

    def test_preprocess_backtest_data_no_date_warning(self, enhanced_data_manager):
        """测试回测数据预处理 - 无date列警告"""
        data = pd.DataFrame({"close": [100, 101, 102], "volume": [1000, 1100, 1200]})

        result = enhanced_data_manager._preprocess_backtest_data(data)

        # 应该返回原始数据（没有技术指标）
        assert "returns" not in result.columns

    def test_load_fund_pool_data_success(self, enhanced_data_manager):
        """测试批量加载资金池数据 - 成功"""
        mock_fund_data = pd.DataFrame(
            {"date": pd.date_range("2023-01-01", periods=5), "value": [100, 101, 102, 103, 104]}
        )

        with patch.object(enhanced_data_manager, "load_fund_data", return_value=mock_fund_data):
            result = enhanced_data_manager.load_fund_pool_data(
                symbols=["fund1", "fund2"], start_date="2023-01-01", end_date="2023-01-05"
            )

            assert isinstance(result, dict)
            assert "fund1" in result
            assert "fund2" in result
            assert len(result["fund1"]) == 5

    def test_load_fund_pool_data_with_exception(self, enhanced_data_manager):
        """测试批量加载资金池数据 - 异常处理"""

        def mock_load_fund_data(*args, **kwargs):
            symbol = kwargs.get("symbol")
            if symbol == "fund_error":
                raise Exception("Load error")
            return pd.DataFrame({"value": [100, 101]})

        with patch.object(enhanced_data_manager, "load_fund_data", side_effect=mock_load_fund_data):
            result = enhanced_data_manager.load_fund_pool_data(
                symbols=["fund_ok", "fund_error"], start_date="2023-01-01", end_date="2023-01-05"
            )

            assert isinstance(result, dict)
            assert "fund_ok" in result
            assert "fund_error" in result
            assert result["fund_ok"] is not None
            assert result["fund_error"] is None

    def test_get_available_indicators(self, enhanced_data_manager):
        """测试获取可用技术指标"""
        with patch.object(
            enhanced_data_manager.technical_indicators, "get_available_indicators"
        ) as mock_get:
            mock_indicators = {"ma": "Moving Average", "rsi": "Relative Strength Index"}
            mock_get.return_value = mock_indicators

            result = enhanced_data_manager.get_available_indicators()

            assert result == mock_indicators
            mock_get.assert_called_once()

    def test_load_cache_metadata_file_exists(self, enhanced_data_manager):
        """测试加载缓存元数据 - 文件存在"""
        import json
        import os
        import tempfile

        # 创建临时缓存目录
        with tempfile.TemporaryDirectory() as temp_dir:
            enhanced_data_manager.cache_dir = temp_dir
            metadata_file = os.path.join(temp_dir, "cache_metadata.json")

            # 创建测试元数据文件
            test_metadata = {"test_symbol": {"data_hash": "abc123", "last_updated": "2023-01-01"}}
            with open(metadata_file, "w", encoding="utf-8") as f:
                json.dump(test_metadata, f)

            # 加载元数据
            enhanced_data_manager._load_cache_metadata()

            assert enhanced_data_manager.cache_metadata == test_metadata

    def test_load_cache_metadata_file_not_exists(self, enhanced_data_manager):
        """测试加载缓存元数据 - 文件不存在"""
        import tempfile

        # 使用不存在的目录
        with tempfile.TemporaryDirectory() as temp_dir:
            enhanced_data_manager.cache_dir = temp_dir
            enhanced_data_manager.cache_metadata = {"old_data": "should_be_cleared"}

            # 加载元数据（文件不存在）
            enhanced_data_manager._load_cache_metadata()

            # 应该保持原有数据不变
            assert "old_data" in enhanced_data_manager.cache_metadata

    def test_load_cache_metadata_invalid_json(self, enhanced_data_manager):
        """测试加载缓存元数据 - 无效JSON"""
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as temp_dir:
            enhanced_data_manager.cache_dir = temp_dir
            metadata_file = os.path.join(temp_dir, "cache_metadata.json")

            # 创建无效JSON文件
            with open(metadata_file, "w", encoding="utf-8") as f:
                f.write("invalid json content")

            # 加载元数据
            enhanced_data_manager._load_cache_metadata()

            # 应该初始化为空字典
            assert enhanced_data_manager.cache_metadata == {}

    def test_save_cache_metadata_success(self, enhanced_data_manager):
        """测试保存缓存元数据 - 成功"""
        import json
        import os
        import tempfile

        with tempfile.TemporaryDirectory() as temp_dir:
            enhanced_data_manager.cache_dir = temp_dir
            metadata_file = os.path.join(temp_dir, "cache_metadata.json")

            # 设置测试数据
            test_metadata = {"test_symbol": {"data_hash": "xyz789", "last_updated": "2023-01-02"}}
            enhanced_data_manager.cache_metadata = test_metadata

            # 保存元数据
            enhanced_data_manager._save_cache_metadata()

            # 验证文件内容
            assert os.path.exists(metadata_file)
            with open(metadata_file, encoding="utf-8") as f:
                saved_data = json.load(f)
            assert saved_data == test_metadata

    def test_update_cache_version(self, enhanced_data_manager):
        """测试更新缓存版本"""
        import tempfile

        with tempfile.TemporaryDirectory() as temp_dir:
            enhanced_data_manager.cache_dir = temp_dir

            # 更新缓存版本
            enhanced_data_manager._update_cache_version("TEST001", "hash123")

            # 验证元数据被更新
            assert "TEST001" in enhanced_data_manager.cache_metadata
            assert enhanced_data_manager.cache_metadata["TEST001"]["data_hash"] == "hash123"
            assert "last_updated" in enhanced_data_manager.cache_metadata["TEST001"]

    def test_get_unified_data_manager_singleton(self):
        """测试获取全局增强数据管理器实例 - 单例模式"""
        from core.unified_data_manager import get_unified_data_manager

        # 获取两次实例
        manager1 = get_unified_data_manager()
        manager2 = get_unified_data_manager()

        # 应该是同一个实例
        assert manager1 is manager2

    def test_clear_cache_specific_symbol(self, enhanced_data_manager):
        """测试清除特定股票的缓存"""
        # 设置测试数据
        enhanced_data_manager.cache["TEST001"] = pd.DataFrame({"price": [100, 101]})
        enhanced_data_manager.cache["TEST002"] = pd.DataFrame({"price": [200, 201]})
        enhanced_data_manager.cache_metadata["TEST001"] = {"hash": "abc"}
        enhanced_data_manager.cache_metadata["TEST002"] = {"hash": "def"}

        with patch.object(enhanced_data_manager.technical_indicators, "clear_cache") as mock_clear:
            # 清除特定股票缓存
            enhanced_data_manager.clear_cache("TEST001")

            # 验证只清除了指定股票的缓存
            assert "TEST001" not in enhanced_data_manager.cache
            assert "TEST002" in enhanced_data_manager.cache
            assert "TEST001" not in enhanced_data_manager.cache_metadata
            assert "TEST002" in enhanced_data_manager.cache_metadata
            mock_clear.assert_called_once_with("TEST001")

    def test_clear_cache_all(self, enhanced_data_manager):
        """测试清除所有缓存"""
        # 设置测试数据
        enhanced_data_manager.cache["TEST001"] = pd.DataFrame({"price": [100, 101]})
        enhanced_data_manager.cache["TEST002"] = pd.DataFrame({"price": [200, 201]})
        enhanced_data_manager.cache_metadata["TEST001"] = {"hash": "abc"}
        enhanced_data_manager.cache_metadata["TEST002"] = {"hash": "def"}

        with patch.object(enhanced_data_manager.technical_indicators, "clear_cache") as mock_clear:
            # 清除所有缓存
            enhanced_data_manager.clear_cache()

            # 验证所有缓存都被清除
            assert len(enhanced_data_manager.cache) == 0
            assert len(enhanced_data_manager.cache_metadata) == 0
            mock_clear.assert_called_once_with(None)

    def test_get_cache_and_set_cache(self, enhanced_data_manager):
        """测试缓存的获取和设置"""
        test_data = pd.DataFrame({"price": [100, 101, 102]})

        # 测试设置缓存
        enhanced_data_manager._set_cache("test_key", test_data)

        # 测试获取缓存
        cached_data = enhanced_data_manager._get_cache("test_key")

        # 验证缓存数据
        assert cached_data is not None
        pd.testing.assert_frame_equal(cached_data, test_data)

        # 测试获取不存在的缓存
        non_existent = enhanced_data_manager._get_cache("non_existent_key")
        assert non_existent is None

    def test_get_data_path_with_base_path(self):
        """测试获取数据路径 - 使用BASE_DATA_PATH"""
        import tempfile
        from pathlib import Path

        from core.unified_data_manager import EnhancedDataManager

        with tempfile.TemporaryDirectory() as temp_dir:
            # 设置类属性
            original_base_path = EnhancedDataManager.BASE_DATA_PATH
            EnhancedDataManager.BASE_DATA_PATH = temp_dir

            try:
                # 获取数据路径
                path = EnhancedDataManager.get_data_path("test", "subdir")

                # 验证路径
                expected_path = Path(temp_dir) / "test" / "subdir"
                assert path == expected_path
            finally:
                # 恢复原始值
                EnhancedDataManager.BASE_DATA_PATH = original_base_path

    def test_get_data_path_default(self):
        """测试获取数据路径 - 使用默认路径"""
        from pathlib import Path

        from core.unified_data_manager import EnhancedDataManager

        # 确保BASE_DATA_PATH为None
        original_base_path = EnhancedDataManager.BASE_DATA_PATH
        EnhancedDataManager.BASE_DATA_PATH = None

        try:
            # 获取数据路径
            path = EnhancedDataManager.get_data_path("test", "subdir")

            # 验证路径
            expected_path = Path("trad_data") / "test" / "subdir"
            assert path == expected_path
        finally:
            # 恢复原始值
            EnhancedDataManager.BASE_DATA_PATH = original_base_path

    def test_get_backtest_data_force_refresh(self, enhanced_data_manager):
        """测试获取回测数据 - 强制刷新"""
        mock_data = pd.DataFrame({"close": [100, 101, 102], "volume": [1000, 1100, 1200]})

        with patch.object(
            enhanced_data_manager.data_loader, "load_stock_data", return_value=mock_data
        ):
            with patch.object(
                enhanced_data_manager, "_preprocess_backtest_data", return_value=mock_data
            ):
                result = enhanced_data_manager.get_backtest_data(
                    symbol="test",
                    start_date="2023-01-01",
                    end_date="2023-12-31",
                    force_refresh=True,
                )

                assert result is not None
                assert len(result) == 3
