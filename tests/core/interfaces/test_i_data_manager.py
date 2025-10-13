"""IDataManager接口测试

测试数据管理接口的定义和契约验证.
"""

from abc import ABC
from datetime import datetime

import pandas as pd
import pytest

from zinfra.interfaces.i_data_manager import IDataManager


class TestIDataManagerInterface:
    """测试IDataManager接口定义"""

    def test_interface_is_abstract(self):
        """测试接口是抽象类"""
        assert issubclass(IDataManager, ABC)

        # 验证不能直接实例�?        with pytest.raises(TypeError):
            IDataManager()

    def test_interface_has_required_methods(self):
        """测试接口包含必需的抽象方�?""
        required_methods = [
            "get_stock_data",
            "get_index_data",
            "get_financial_data",
            "get_multiple_stocks_data",
            "validate_data",
            "clear_cache",
            "get_cache_stats",
            "health_check",
        ]

        for method_name in required_methods:
            assert hasattr(IDataManager, method_name)
            method = getattr(IDataManager, method_name)
            assert getattr(method, "__isabstractmethod__", False), (
                f"{method_name} should be abstract"
            )


class MockDataManager(IDataManager):
    """IDataManager的模拟实现，用于测试"""

    def __init__(self):
        self._cache = {}
        self._cache_stats = {"hits": 0, "misses": 0, "size": 0}

    def get_stock_data(self, symbol, start_date, end_date, frequency="daily", **kwargs):
        # 模拟返回股票数据
        from datetime import datetime

        import pandas as pd

        if isinstance(start_date, str):
            start_date = datetime.strptime(start_date, "%Y-%m-%d")
        if isinstance(end_date, str):
            end_date = datetime.strptime(end_date, "%Y-%m-%d")

        dates = pd.date_range(start=start_date, end=end_date, freq="D")
        return pd.DataFrame(
            {
                "symbol": [symbol] * len(dates),
                "date": dates,
                "open": [100.0] * len(dates),
                "high": [105.0] * len(dates),
                "low": [95.0] * len(dates),
                "close": [102.0] * len(dates),
                "volume": [1000000] * len(dates),
            }
        )

    def get_index_data(self, index_code, start_date, end_date, **kwargs):
        # 模拟返回指数数据
        from datetime import datetime

        import pandas as pd

        if isinstance(start_date, str):
            start_date = datetime.strptime(start_date, "%Y-%m-%d")
        if isinstance(end_date, str):
            end_date = datetime.strptime(end_date, "%Y-%m-%d")

        dates = pd.date_range(start=start_date, end=end_date, freq="D")
        return pd.DataFrame(
            {
                "index_code": [index_code] * len(dates),
                "date": dates,
                "open": [3000.0] * len(dates),
                "high": [3100.0] * len(dates),
                "low": [2900.0] * len(dates),
                "close": [3050.0] * len(dates),
                "volume": [50000000] * len(dates),
            }
        )

    def get_financial_data(self, symbol, report_type="annual", **kwargs):
        # 模拟返回财务数据
        import pandas as pd

        return pd.DataFrame(
            {
                "symbol": [symbol],
                "report_type": [report_type],
                "revenue": [1000000000],
                "profit": [100000000],
                "assets": [5000000000],
            }
        )

    def get_stock_basic_info(self, symbol=None, **kwargs):
        """模拟获取股票基本信息"""
        if symbol:
            return {
                "symbol": symbol,
                "name": f"Stock {symbol}",
                "industry": "Technology",
                "market": "Main Board",
            }
        else:
            # 返回所有股票基本信�?            return pd.DataFrame(
                [
                    {"symbol": "000001.SZ", "name": "Stock A", "industry": "Finance"},
                    {"symbol": "000002.SZ", "name": "Stock B", "industry": "Technology"},
                ]
            )

    def get_trade_calendar(self, start_date, end_date, **kwargs):
        """模拟获取交易日历"""
        # 返回工作日作为交易日
        dates = pd.date_range(start=start_date, end=end_date, freq="B")
        return pd.DataFrame({"cal_date": dates, "is_open": [1] * len(dates)})

    def get_multiple_stocks_data(self, symbols, start_date, end_date, frequency="daily", **kwargs):
        # 批量获取多只股票数据
        result = {}
        for symbol in symbols:
            result[symbol] = self.get_stock_data(symbol, start_date, end_date, frequency, **kwargs)
        return result

    def validate_data(self, data, data_type="stock", **kwargs):
        # 简单的数据验证
        if data is None:
            return False

        if hasattr(data, "empty") and data.empty:
            return False

        required_columns = {
            "stock": ["open", "high", "low", "close", "volume"],
            "index": ["open", "high", "low", "close", "volume"],
            "financial": ["symbol", "report_type"],
        }

        if data_type in required_columns:
            return all(col in data.columns for col in required_columns[data_type])
        return True

    def clear_cache(self, cache_type=None):
        """模拟清空缓存"""
        if cache_type is None:
            self._cache.clear()
            self._cache_stats["size"] = 0
        else:
            # 简化的缓存清理逻辑
            keys_to_remove = []
            for key in self._cache.keys():
                if cache_type in key:
                    keys_to_remove.append(key)

            for key in keys_to_remove:
                del self._cache[key]

            self._cache_stats["size"] = len(self._cache)

        return True

    def get_cache_stats(self):
        return self._cache_stats.copy()

    def health_check(self):
        return {"status": "healthy", "cache_size": len(self._cache), "last_check": "now"}


class TestIDataManagerContract:
    """测试IDataManager接口契约"""

    @pytest.fixture
    def data_manager(self):
        """提供数据管理器实�?""
        return MockDataManager()

    def test_get_stock_data_contract(self, data_manager):
        """测试获取股票数据的契�?""
        # 测试基本调用
        result = data_manager.get_stock_data(
            symbol="000001.SZ", start_date="2023-01-01", end_date="2023-01-10"
        )

        assert result is not None
        assert isinstance(result, pd.DataFrame)
        assert not result.empty
        assert all(col in result.columns for col in ["open", "high", "low", "close", "volume"])

        # 测试不同频率
        result_1min = data_manager.get_stock_data(
            symbol="000001.SZ", start_date="2023-01-01", end_date="2023-01-01", frequency="1min"
        )
        assert result_1min is not None

        # 测试datetime参数
        result_dt = data_manager.get_stock_data(
            symbol="000001.SZ", start_date=datetime(2023, 1, 1), end_date=datetime(2023, 1, 10)
        )
        assert result_dt is not None

    def test_get_index_data_contract(self, data_manager):
        """测试获取指数数据的契�?""
        result = data_manager.get_index_data(
            index_code="000001.SH", start_date="2023-01-01", end_date="2023-01-10"
        )

        assert result is not None
        assert isinstance(result, pd.DataFrame)
        assert not result.empty
        assert all(col in result.columns for col in ["open", "high", "low", "close", "volume"])

    def test_get_financial_data_contract(self, data_manager):
        """测试获取财务数据的契�?""
        # 测试年报数据
        result = data_manager.get_financial_data(symbol="000001.SZ", report_type="annual")

        assert result is not None
        assert isinstance(result, pd.DataFrame)

        # 测试季报数据
        result_q = data_manager.get_financial_data(symbol="000001.SZ", report_type="quarterly")
        assert result_q is not None

    def test_get_stock_basic_info_contract(self, data_manager):
        """测试获取股票基本信息的契�?""
        # 测试单个股票
        result = data_manager.get_stock_basic_info(symbol="000001.SZ")
        assert result is not None
        assert isinstance(result, dict)
        assert "symbol" in result
        assert "name" in result

        # 测试所有股�?        result_all = data_manager.get_stock_basic_info()
        assert result_all is not None
        assert isinstance(result_all, pd.DataFrame)
        assert "symbol" in result_all.columns
        assert "name" in result_all.columns

    def test_get_trade_calendar_contract(self, data_manager):
        """测试获取交易日历的契�?""
        result = data_manager.get_trade_calendar(start_date="2023-01-01", end_date="2023-01-31")

        assert result is not None
        assert isinstance(result, pd.DataFrame)
        assert "cal_date" in result.columns
        assert "is_open" in result.columns

    def test_validate_data_contract(self, data_manager):
        """测试数据验证的契�?""
        # 创建有效数据
        valid_data = pd.DataFrame(
            {"open": [100.0], "high": [105.0], "low": [95.0], "close": [102.0], "volume": [1000000]}
        )

        assert data_manager.validate_data(valid_data, "stock") is True

        # 测试无效数据
        invalid_data = pd.DataFrame({"price": [100.0]})
        assert data_manager.validate_data(invalid_data, "stock") is False

        # 测试空数�?        empty_data = pd.DataFrame()
        assert data_manager.validate_data(empty_data, "stock") is False

        # 测试None
        assert data_manager.validate_data(None, "stock") is False

    def test_clear_cache_contract(self, data_manager):
        """测试清空缓存的契�?""
        # 先获取一些数据以填充缓存
        data_manager.get_stock_data("000001.SZ", "2023-01-01", "2023-01-10")
        data_manager.get_index_data("000001.SH", "2023-01-01", "2023-01-10")

        # 测试清空特定类型缓存
        result = data_manager.clear_cache("stock")
        assert result is True

        # 测试清空所有缓�?        result_all = data_manager.clear_cache()
        assert result_all is True

    def test_parameter_flexibility(self, data_manager):
        """测试参数灵活�?""
        # 测试kwargs参数传�?        result = data_manager.get_stock_data(
            symbol="000001.SZ",
            start_date="2023-01-01",
            end_date="2023-01-10",
            adjust="qfq",  # 额外参数
            source="tushare",  # 额外参数
        )
        assert result is not None

        # 测试其他方法的kwargs
        result_idx = data_manager.get_index_data(
            index_code="000001.SH", start_date="2023-01-01", end_date="2023-01-10", source="tushare"
        )
        assert result_idx is not None
