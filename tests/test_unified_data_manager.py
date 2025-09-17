"""统一数据管理器测试

测试UnifiedDataManager和相关适配器的功能。
"""

from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from core.technical_indicators import TechnicalIndicators
from core.unified_data_manager import UnifiedDataManager, get_unified_data_manager


class TestUnifiedDataManager:
    """UnifiedDataManager测试类"""

    @pytest.fixture
    def sample_data(self):
        """创建测试数据"""
        dates = pd.date_range("2023-01-01", periods=100, freq="D")
        data = pd.DataFrame(
            {
                "symbol": ["TEST"] * 100,
                "date": dates,
                "open": np.random.uniform(10, 20, 100),
                "high": np.random.uniform(15, 25, 100),
                "low": np.random.uniform(5, 15, 100),
                "close": np.random.uniform(10, 20, 100),
                "volume": np.random.randint(1000, 10000, 100),
            }
        )
        data.set_index("date", inplace=True)
        return data

    @pytest.fixture
    def data_manager(self):
        """创建数据管理器实例"""
        return UnifiedDataManager()

    def test_initialization(self, data_manager):
        """测试初始化"""
        assert data_manager is not None
        assert hasattr(data_manager, "cache")
        assert hasattr(data_manager, "indicators")
        assert isinstance(data_manager.indicators, TechnicalIndicators)

    @patch.object(UnifiedDataManager, "load_stock_data")
    def test_get_data_with_cache(self, mock_load_data, data_manager, sample_data):
        """测试带缓存的数据获取"""
        # 模拟数据加载
        mock_load_data.return_value = sample_data

        # 第一次调用
        result1 = data_manager.get_data("TEST", "2023-01-01", "2023-03-31")

        # 第二次调用（应该使用缓存）
        result2 = data_manager.get_data("TEST", "2023-01-01", "2023-03-31")

        # 验证结果
        assert not result1.empty
        assert not result2.empty
        pd.testing.assert_frame_equal(result1, result2)

        # 验证调用了数据加载方法
        assert mock_load_data.call_count >= 1

    @patch.object(UnifiedDataManager, "load_stock_data")
    def test_get_data_with_indicators(self, mock_load_data, data_manager, sample_data):
        """测试带技术指标的数据获取"""
        # 添加技术指标列到测试数据
        sample_data_with_indicators = sample_data.copy()
        sample_data_with_indicators["sma_20"] = sample_data["close"].rolling(20).mean()
        sample_data_with_indicators["macd"] = sample_data["close"] * 0.1  # 简单模拟

        # 模拟数据加载
        mock_load_data.return_value = sample_data_with_indicators

        # 获取带指标的数据
        result = data_manager.get_data(
            "TEST", "2023-01-01", "2023-03-31", indicators=["sma", "macd"]
        )

        # 验证结果包含指标
        assert not result.empty
        assert "sma_20" in result.columns or any("sma" in col for col in result.columns)

    def test_get_stock_pool_data(self, data_manager):
        """测试股票池数据获取"""
        with patch.object(data_manager, "get_backtest_data") as mock_get_data:
            mock_get_data.return_value = pd.DataFrame(
                {"close": [10, 11, 12], "volume": [1000, 1100, 1200]}
            )

            symbols = ["TEST1", "TEST2"]
            result = data_manager.get_stock_pool_data(symbols, "2023-01-01", "2023-01-31")

            assert isinstance(result, dict)
            assert len(result) == len(symbols)
            assert mock_get_data.call_count == len(symbols)

    def test_preprocess_data(self, data_manager, sample_data):
        """测试数据预处理"""
        # 添加一些缺失值
        sample_data.loc[sample_data.index[10:15], "close"] = np.nan

        processed = data_manager._preprocess_data(sample_data)

        # 验证预处理结果
        assert not processed.empty
        assert processed.index.is_monotonic_increasing
        # 验证缺失值被填充
        assert not processed["close"].isna().any()

    def test_cache_operations(self, data_manager):
        """测试缓存操作"""
        # 测试缓存设置和获取
        test_data = pd.DataFrame({"test": [1, 2, 3]})
        cache_key = "test_key"

        data_manager._set_cache(cache_key, test_data)
        cached_data = data_manager._get_cache(cache_key)

        assert cached_data is not None
        pd.testing.assert_frame_equal(test_data, cached_data)

        # 测试缓存清除
        data_manager.clear_cache(cache_key)
        assert data_manager._get_cache(cache_key) is None

    def test_singleton_pattern(self):
        """测试单例模式"""
        manager1 = get_unified_data_manager()
        manager2 = get_unified_data_manager()

        assert manager1 is manager2


# TestBacktestDataManagerAdapter类已删除，因为适配器类不存在


class TestTechnicalIndicators:
    """技术指标测试类"""

    @pytest.fixture
    def indicators(self):
        """创建技术指标实例"""
        return TechnicalIndicators()

    def test_initialization(self, indicators):
        """测试初始化"""
        assert indicators is not None
        assert hasattr(indicators, "data_manager")

    def test_available_indicators(self, indicators):
        """测试可用指标列表"""
        available = indicators.get_available_indicators()
        assert isinstance(available, dict)
        assert len(available) > 0

    def test_calculate_indicators(self, indicators):
        """测试指标计算"""
        # 创建测试数据
        sample_data = pd.DataFrame(
            {
                "open": [9.5, 10.5, 11.5, 12.5, 13.5, 14.5, 15.5, 16.5, 17.5, 18.5, 19.5],
                "high": [11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21],
                "low": [9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19],
                "close": [10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20],
                "volume": [1000] * 11,
            }
        )

        # 直接使用DataFrame计算指标
        result = indicators.calculate_indicators(
            sample_data, [{"name": "sma", "params": {"period": 5}}], "TEST"
        )

        assert result is not None
        assert not result.empty


class TestIntegration:
    """集成测试类"""

    @pytest.fixture
    def data_manager(self):
        """创建数据管理器实例"""
        return UnifiedDataManager()

    @pytest.fixture
    def mock_data_loader(self):
        """模拟数据加载器"""
        # 创建测试数据
        dates = pd.date_range("2023-01-01", periods=30, freq="D")
        test_data = pd.DataFrame(
            {
                "symbol": ["TEST"] * 30,
                "date": dates,
                "open": np.random.uniform(10, 20, 30),
                "high": np.random.uniform(15, 25, 30),
                "low": np.random.uniform(5, 15, 30),
                "close": np.random.uniform(10, 20, 30),
                "volume": np.random.randint(1000, 10000, 30),
            }
        ).set_index("date")

        with patch.object(UnifiedDataManager, "load_stock_data", return_value=test_data) as mock:
            yield mock

    def test_end_to_end_workflow(self, mock_data_loader):
        """测试端到端工作流"""
        # 创建管理器
        manager = get_unified_data_manager()

        # 获取数据
        data = manager.get_data("TEST", "2023-01-01", "2023-01-31")

        # 验证数据
        assert not data.empty
        assert "close" in data.columns

        # 获取股票池数据
        pool_data = manager.get_stock_pool_data(["TEST"], "2023-01-01", "2023-01-31")

        assert isinstance(pool_data, dict)
        assert "TEST" in pool_data

        # 清除缓存
        manager.clear_cache()

    def test_enhanced_data_manager_methods(self):
        """测试增强数据管理器的方法"""
        manager = get_unified_data_manager()

        # 测试方法存在性
        assert hasattr(manager, "load_stock_data")
        assert hasattr(manager, "get_data")
        assert hasattr(manager, "get_stock_pool_data")
        assert hasattr(manager, "get_fund_data")
        assert hasattr(manager, "clear_cache")

        # 测试单例模式
        manager2 = get_unified_data_manager()
        assert manager is manager2

    def test_get_fund_data_success(self, data_manager):
        """测试成功获取资金数据"""
        with patch(
            "trad_data.sources.tushare.tushare_loader.TushareLoader"
        ) as mock_tushare_loader_class:
            # 创建mock实例
            mock_tushare_loader = mock_tushare_loader_class.return_value

            # 模拟资金数据
            mock_fund_data = {
                "margin": pd.DataFrame(
                    {
                        "date": ["2023-01-01", "2023-01-02"],
                        "margin_balance": [1000000, 1100000],
                        "short_balance": [500000, 550000],
                    }
                ),
                "moneyflow": pd.DataFrame(
                    {"date": ["2023-01-01", "2023-01-02"], "net_inflow": [2000000, -1500000]}
                ),
            }

            # 配置mock
            mock_tushare_loader.get_fund_data.return_value = mock_fund_data

            # 调用方法
            result = data_manager.get_fund_data("000001", "2023-01-01", "2023-01-31")

            # 验证结果
            assert result is not None
            assert isinstance(result, dict)
            assert "margin" in result
            assert "moneyflow" in result

            # 验证调用参数
            mock_tushare_loader.get_fund_data.assert_called_once_with(
                start_date="20230101", end_date="20230131"
            )

    def test_get_fund_data_with_default_dates(self, data_manager):
        """测试使用默认日期获取资金数据"""
        with patch(
            "trad_data.sources.tushare.tushare_loader.TushareLoader"
        ) as mock_tushare_loader_class:
            from datetime import datetime

            # 创建mock实例
            mock_tushare_loader = mock_tushare_loader_class.return_value

            # 模拟资金数据
            mock_fund_data = {
                "margin": pd.DataFrame({"date": ["2023-01-01"], "margin_balance": [1000000]})
            }

            mock_tushare_loader.get_fund_data.return_value = mock_fund_data

            # 调用方法（不指定日期）
            with patch("datetime.datetime") as mock_datetime:
                mock_datetime.now.return_value = datetime(2024, 1, 1)
                mock_datetime.strptime.side_effect = datetime.strptime

                result = data_manager.get_fund_data("000001")

            # 验证结果
            assert result is not None

            # 验证调用了TushareLoader，且使用了3年前的开始日期
            call_args = mock_tushare_loader.get_fund_data.call_args
            assert call_args[1]["end_date"] == "20240101"
            # 开始日期应该是3年前
            start_date = call_args[1]["start_date"]
            assert start_date == "20210101"  # 3年前

    def test_get_fund_data_empty_result(self, data_manager):
        """测试获取空资金数据"""
        with patch(
            "trad_data.sources.tushare.tushare_loader.TushareLoader"
        ) as mock_tushare_loader_class:
            # 创建mock实例
            mock_tushare_loader = mock_tushare_loader_class.return_value

            # 模拟空数据
            mock_fund_data = {}
            mock_tushare_loader.get_fund_data.return_value = mock_fund_data

            # 调用方法
            result = data_manager.get_fund_data("000001", "2023-01-01", "2023-01-31")

            # 验证结果为None（因为数据为空）
            assert result is None

    def test_get_fund_data_with_cache(self, data_manager):
        """测试带缓存的资金数据获取"""
        with patch(
            "trad_data.sources.tushare.tushare_loader.TushareLoader"
        ) as mock_tushare_loader_class:
            # 创建mock实例
            mock_tushare_loader = mock_tushare_loader_class.return_value

            # 模拟资金数据
            mock_fund_data = {
                "margin": pd.DataFrame({"date": ["2023-01-01"], "margin_balance": [1000000]})
            }

            mock_tushare_loader.get_fund_data.return_value = mock_fund_data

            # 第一次调用
            result1 = data_manager.get_fund_data(
                "000001", "2023-01-01", "2023-01-31", use_cache=True
            )

            # 第二次调用（应该使用缓存）
            result2 = data_manager.get_fund_data(
                "000001", "2023-01-01", "2023-01-31", use_cache=True
            )

            # 验证结果
            assert result1 is not None
            assert result2 is not None
            assert result1 == result2

            # 验证只调用了一次TushareLoader（第二次使用缓存）
            assert mock_tushare_loader.get_fund_data.call_count == 1

    def test_get_fund_data_batch_success(self, data_manager):
        """测试批量获取资金数据成功"""
        with patch.object(data_manager, "get_fund_data") as mock_get_fund_data:
            # 模拟单个资金数据获取
            mock_fund_data = {
                "margin": pd.DataFrame({"date": ["2023-01-01"], "margin_balance": [1000000]})
            }
            mock_get_fund_data.return_value = mock_fund_data

            # 调用批量获取方法
            symbols = ["000001", "000002"]
            results = data_manager.get_fund_data_batch(
                symbols=symbols, start_date="2023-01-01", end_date="2023-01-31"
            )

            # 验证结果
            assert isinstance(results, dict)
            assert len(results) == 2
            assert "000001" in results
            assert "000002" in results
            assert results["000001"] == mock_fund_data
            assert results["000002"] == mock_fund_data

            # 验证调用次数
            assert mock_get_fund_data.call_count == 2

    def test_save_fund_data_to_files_success(self, data_manager, tmp_path):
        """测试保存资金数据到文件成功"""
        # 设置临时数据目录
        with patch.object(data_manager, "get_config_value") as mock_get_config:
            mock_get_config.return_value = str(tmp_path)

            # 准备测试数据
            fund_data = {
                "margin": pd.DataFrame(
                    {"date": ["2023-01-01", "2023-01-02"], "margin_balance": [1000000, 1100000]}
                ),
                "moneyflow": pd.DataFrame(
                    {"date": ["2023-01-01", "2023-01-02"], "net_inflow": [2000000, -1500000]}
                ),
            }

            # 调用保存方法
            result = data_manager.save_fund_data_to_files(fund_data=fund_data, symbol="000001")

            # 验证结果
            assert result is True

            # 验证文件是否创建
            fund_dir = tmp_path / "trad_data" / "unified" / "raw" / "fund"
            assert fund_dir.exists()

            margin_file = fund_dir / "000001_margin.csv"
            moneyflow_file = fund_dir / "000001_moneyflow.csv"
            assert margin_file.exists()
            assert moneyflow_file.exists()

            # 验证文件内容
            saved_margin = pd.read_csv(margin_file)
            assert len(saved_margin) == 2
            assert "date" in saved_margin.columns
            assert "margin_balance" in saved_margin.columns

    def test_save_fund_data_to_files_empty_data(self, data_manager):
        """测试保存空资金数据"""
        # 测试空数据
        result = data_manager.save_fund_data_to_files(fund_data=None, symbol="000001")
        assert result is False

        # 测试空字典
        result = data_manager.save_fund_data_to_files(fund_data={}, symbol="000001")
        assert result is False

    def test_get_fund_data_force_refresh(self, data_manager):
        """测试强制刷新资金数据"""
        with patch(
            "trad_data.sources.tushare.tushare_loader.TushareLoader"
        ) as mock_tushare_loader_class:
            # 创建mock实例
            mock_tushare_loader = mock_tushare_loader_class.return_value

            # 模拟资金数据
            mock_fund_data = {
                "margin": pd.DataFrame({"date": ["2023-01-01"], "margin_balance": [1000000]})
            }

            mock_tushare_loader.get_fund_data.return_value = mock_fund_data

            # 第一次调用
            result1 = data_manager.get_fund_data(
                "000001", "2023-01-01", "2023-01-31", use_cache=True
            )

            # 第二次调用（强制刷新）
            result2 = data_manager.get_fund_data(
                "000001", "2023-01-01", "2023-01-31", use_cache=True, force_refresh=True
            )

            # 验证结果
            assert result1 is not None
            assert result2 is not None

            # 验证调用了两次TushareLoader（强制刷新忽略缓存）
            assert mock_tushare_loader_class.call_count == 2

    def test_get_fund_data_exception_handling(self, data_manager):
        """测试资金数据获取异常处理"""
        with patch(
            "trad_data.sources.tushare.tushare_loader.TushareLoader"
        ) as mock_tushare_loader_class:
            # 模拟TushareLoader创建时抛出异常
            mock_tushare_loader_class.side_effect = Exception("数据源连接失败")

            # 调用方法
            result = data_manager.get_fund_data("000001", "2023-01-01", "2023-01-31")

            # 验证结果为None
            assert result is None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
