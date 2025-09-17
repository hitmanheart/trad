"""EnhancedDataManagerImpl 实现测试

测试 EnhancedDataManagerImpl 是否正确实现了 IDataManager 接口
"""

from datetime import datetime
from unittest.mock import Mock, patch

import pandas as pd
import pytest

from core.data.enhanced_data_manager_impl import EnhancedDataManagerImpl
from core.interfaces.i_data_manager import IDataManager
from core.unified_data_manager import EnhancedDataManager


class TestEnhancedDataManagerImpl:
    """EnhancedDataManagerImpl 实现测试"""

    def setup_method(self):
        """测试前设置"""
        # 创建模拟的 EnhancedDataManager
        self.mock_enhanced_manager = Mock(spec=EnhancedDataManager)
        self.mock_cache_manager = Mock()

        # 创建被测试的实例
        self.data_manager_impl = EnhancedDataManagerImpl(
            enhanced_manager=self.mock_enhanced_manager, cache_manager=self.mock_cache_manager
        )

    def test_implements_interface(self):
        """测试是否实现了 IDataManager 接口"""
        assert isinstance(self.data_manager_impl, IDataManager)

    def test_get_stock_data_signature(self):
        """测试 get_stock_data 方法签名"""
        # 准备测试数据
        test_data = pd.DataFrame(
            {
                "open": [10.0, 11.0],
                "high": [12.0, 13.0],
                "low": [9.0, 10.0],
                "close": [11.0, 12.0],
                "volume": [1000, 1100],
            }
        )

        self.mock_enhanced_manager.load_stock_data.return_value = test_data

        # 测试方法调用
        result = self.data_manager_impl.get_stock_data(
            symbol="000001.SZ", start_date="2023-01-01", end_date="2023-01-31", frequency="1d"
        )

        # 验证调用
        self.mock_enhanced_manager.load_stock_data.assert_called_once()
        assert result is not None

    def test_get_index_data_signature(self):
        """测试 get_index_data 方法签名"""
        test_data = pd.DataFrame(
            {
                "open": [3000.0],
                "high": [3100.0],
                "low": [2900.0],
                "close": [3050.0],
                "volume": [1000000],
            }
        )

        # 模拟data_loader
        mock_data_loader = Mock()
        mock_data_loader.load_index_data.return_value = test_data
        self.mock_enhanced_manager.data_loader = mock_data_loader

        # 测试方法调用
        result = self.data_manager_impl.get_index_data(
            index_code="000001.SH",
            start_date=datetime(2023, 1, 1),
            end_date=datetime(2023, 1, 31),
            frequency="1d",
        )

        # 验证调用
        mock_data_loader.load_index_data.assert_called_once()
        assert result is not None

    def test_get_financial_data_signature(self):
        """测试 get_financial_data 方法签名"""
        test_data = pd.DataFrame({"revenue": [1000000], "profit": [100000], "assets": [5000000]})

        self.mock_enhanced_manager.get_fund_data.return_value = test_data

        # 测试方法调用
        result = self.data_manager_impl.get_financial_data(
            symbol="000001.SZ", report_type="annual", start_date="2023-01-01", end_date="2023-12-31"
        )

        # 验证调用
        self.mock_enhanced_manager.get_fund_data.assert_called_once()
        assert result is not None

    def test_get_multiple_stocks_data_signature(self):
        """测试 get_multiple_stocks_data 方法签名"""
        symbols = ["000001.SZ", "000002.SZ"]
        test_data_1 = pd.DataFrame({"close": [10.0, 11.0]})
        test_data_2 = pd.DataFrame({"close": [20.0, 21.0]})

        # 模拟批量数据获取
        expected_result = {"000001.SZ": test_data_1, "000002.SZ": test_data_2}
        self.mock_enhanced_manager.load_stock_pool_data.return_value = expected_result

        # 测试方法调用
        result = self.data_manager_impl.get_multiple_stocks_data(
            symbols=symbols, start_date="2023-01-01", end_date="2023-01-31", frequency="1d"
        )

        # 验证结果
        assert isinstance(result, dict)
        assert len(result) == 2
        assert "000001.SZ" in result
        assert "000002.SZ" in result

    def test_validate_data_signature(self):
        """测试 validate_data 方法签名"""
        test_data = pd.DataFrame(
            {"open": [10.0], "high": [12.0], "low": [9.0], "close": [11.0], "volume": [1000]}
        )

        # 测试方法调用
        result = self.data_manager_impl.validate_data(data=test_data, data_type="stock")

        # 验证返回值类型
        assert isinstance(result, bool)

    def test_clear_cache_signature(self):
        """测试 clear_cache 方法签名"""
        # 测试方法调用
        result = self.data_manager_impl.clear_cache(symbol="000001.SZ", data_type="stock")

        # 验证返回值类型
        assert isinstance(result, bool)

    def test_get_cache_stats_signature(self):
        """测试 get_cache_stats 方法签名"""
        # 模拟缓存管理器返回值
        mock_stats = {"total_size": 1024, "hit_rate": 0.85}

        # 使用 patch 来模拟 asyncio.run
        with patch("asyncio.run") as mock_asyncio_run:
            mock_asyncio_run.return_value = mock_stats

            # 测试方法调用
            result = self.data_manager_impl.get_cache_stats()

            # 验证返回值类型
            assert isinstance(result, dict)

    def test_health_check_signature(self):
        """测试 health_check 方法签名"""
        # 测试方法调用
        result = self.data_manager_impl.health_check()

        # 验证返回值类型和结构
        assert isinstance(result, dict)
        assert "status" in result
        assert "timestamp" in result
        assert "components" in result

    def test_error_handling(self):
        """测试错误处理"""
        # 模拟异常
        self.mock_enhanced_manager.load_stock_data.side_effect = Exception("测试异常")

        # 测试异常处理
        result = self.data_manager_impl.get_stock_data(
            symbol="INVALID", start_date="2023-01-01", end_date="2023-01-31"
        )

        # 验证异常被正确处理
        assert result is None

    def test_date_conversion(self):
        """测试日期转换功能"""
        test_data = pd.DataFrame({"close": [10.0]})
        self.mock_enhanced_manager.load_stock_data.return_value = test_data

        # 测试字符串日期
        result1 = self.data_manager_impl.get_stock_data(
            symbol="000001.SZ", start_date="2023-01-01", end_date="2023-01-31"
        )

        # 测试 datetime 对象
        result2 = self.data_manager_impl.get_stock_data(
            symbol="000001.SZ", start_date=datetime(2023, 1, 1), end_date=datetime(2023, 1, 31)
        )

        # 验证两种方式都能正常工作
        assert result1 is not None
        assert result2 is not None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
