"""IDataManager interface tests

Test data management interface definition and contract validation.
"""

from abc import ABC
from datetime import datetime
from typing import TypeAlias

import pandas as pd
import pytest

from zinfra.interfaces.i_data_manager import IDataManager

DateLike: TypeAlias = str | datetime
TableLike: TypeAlias = pd.DataFrame | dict[str, object]


class TestIDataManagerInterface:
    """Test IDataManager interface definition"""

    def test_interface_is_abstract(self) -> None:
        """Test interface is abstract class"""
        assert issubclass(IDataManager, ABC)

        # Verify cannot instantiate directly
        with pytest.raises(TypeError):
            IDataManager.__call__()

    def test_interface_has_required_methods(self) -> None:
        """Test interface contains required abstract methods"""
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
    """Mock implementation of IDataManager for testing"""

    def __init__(self) -> None:
        self._cache: dict[str, TableLike] = {}
        self._cache_stats: dict[str, int] = {"hits": 0, "misses": 0, "size": 0}

    def get_stock_data(
        self,
        symbol: str,
        start_date: DateLike,
        end_date: DateLike,
        frequency: str = "daily",
        **kwargs: object,
    ) -> pd.DataFrame:
        # Mock return stock data
        from datetime import datetime

        _ = frequency
        _ = kwargs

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

    def get_index_data(
        self,
        index_code: str,
        start_date: DateLike,
        end_date: DateLike,
        frequency: str = "daily",
        **kwargs: object,
    ) -> pd.DataFrame:
        # Mock return index data
        from datetime import datetime

        _ = frequency
        _ = kwargs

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

    def get_financial_data(
        self,
        symbol: str,
        report_type: str = "annual",
        **kwargs: object,
    ) -> pd.DataFrame:
        # Mock return financial data
        _ = kwargs

        return pd.DataFrame(
            {
                "symbol": [symbol],
                "report_type": [report_type],
                "revenue": [1000000000],
                "profit": [100000000],
                "assets": [5000000000],
            }
        )

    def get_stock_basic_info(
        self,
        symbol: str | None = None,
        **kwargs: object,
    ) -> dict[str, object] | pd.DataFrame:
        """Mock get stock basic info"""
        _ = kwargs
        if symbol:
            return {
                "symbol": symbol,
                "name": f"Stock {symbol}",
                "industry": "Technology",
                "market": "Main Board",
            }
        else:
            # Return all stock basic info
            return pd.DataFrame(
                [
                    {"symbol": "000001.SZ", "name": "Stock A", "industry": "Finance"},
                    {"symbol": "000002.SZ", "name": "Stock B", "industry": "Technology"},
                ]
            )

    def get_trade_calendar(
        self,
        start_date: DateLike,
        end_date: DateLike,
        **kwargs: object,
    ) -> pd.DataFrame:
        """Mock get trade calendar"""
        _ = kwargs
        # Return business days as trading days
        dates = pd.date_range(start=start_date, end=end_date, freq="B")
        return pd.DataFrame({"cal_date": dates, "is_open": [1] * len(dates)})

    def get_multiple_stocks_data(
        self,
        symbols: list[str],
        start_date: DateLike,
        end_date: DateLike,
        frequency: str = "daily",
        **kwargs: object,
    ) -> dict[str, pd.DataFrame]:
        # Batch get multiple stocks data
        result: dict[str, pd.DataFrame] = {}
        for symbol in symbols:
            result[symbol] = self.get_stock_data(symbol, start_date, end_date, frequency, **kwargs)
        return result

    def validate_data(self, data: object, data_type: str = "stock", **kwargs: object) -> bool:
        # Simple data validation
        _ = kwargs
        if data is None:
            return False

        if hasattr(data, "empty") and data.empty:
            return False

        required_columns = {
            "stock": ["open", "high", "low", "close", "volume"],
            "index": ["open", "high", "low", "close", "volume"],
            "financial": ["symbol", "report_type"],
        }

        if data_type in required_columns and isinstance(data, pd.DataFrame):
            return all(col in data.columns for col in required_columns[data_type])
        return True

    def clear_cache(self, symbol: str | None = None, data_type: str | None = None) -> bool:
        """Mock clear cache"""
        if symbol is None and data_type is None:
            self._cache.clear()
            self._cache_stats["size"] = 0
        else:
            # Simplified cache clearing logic
            keys_to_remove: list[str] = []
            for key in self._cache:
                if (symbol and symbol in key) or (data_type and data_type in key):
                    keys_to_remove.append(key)

            for key in keys_to_remove:
                del self._cache[key]

            self._cache_stats["size"] = len(self._cache)

        return True

    def get_cache_stats(self) -> dict[str, int]:
        return self._cache_stats.copy()

    def get_validation_service(self) -> object:
        """返回最小验证服务占位，满足接口契约"""

        class _ValidationService:
            def validate(self, data: object, data_type: str = "stock") -> bool:
                _ = data_type
                return True if data is not None else False

        return _ValidationService()

    def health_check(self) -> dict[str, str | int]:
        return {"status": "healthy", "cache_size": len(self._cache), "last_check": "now"}


class TestIDataManagerContract:
    """Test IDataManager interface contract"""

    @pytest.fixture
    def data_manager(self) -> MockDataManager:
        """Provide data manager instance"""
        return MockDataManager()

    def test_get_stock_data_contract(self, data_manager: MockDataManager) -> None:
        """Test get stock data contract"""
        # Test basic call
        result = data_manager.get_stock_data(
            symbol="000001.SZ", start_date="2023-01-01", end_date="2023-01-10"
        )

        assert result is not None
        assert isinstance(result, pd.DataFrame)
        assert not result.empty
        assert all(col in result.columns for col in ["open", "high", "low", "close", "volume"])

        # Test different frequency
        result_1min = data_manager.get_stock_data(
            symbol="000001.SZ", start_date="2023-01-01", end_date="2023-01-01", frequency="1min"
        )
        assert result_1min is not None

        # Test datetime parameters
        result_dt = data_manager.get_stock_data(
            symbol="000001.SZ", start_date=datetime(2023, 1, 1), end_date=datetime(2023, 1, 10)
        )
        assert result_dt is not None

    def test_get_index_data_contract(self, data_manager: MockDataManager) -> None:
        """Test get index data contract"""
        result = data_manager.get_index_data(
            index_code="000001.SH", start_date="2023-01-01", end_date="2023-01-10"
        )

        assert result is not None
        assert isinstance(result, pd.DataFrame)
        assert not result.empty
        assert all(col in result.columns for col in ["open", "high", "low", "close", "volume"])

    def test_get_financial_data_contract(self, data_manager: MockDataManager) -> None:
        """Test get financial data contract"""
        # Test annual report data
        result = data_manager.get_financial_data(symbol="000001.SZ", report_type="annual")

        assert result is not None
        assert isinstance(result, pd.DataFrame)

        # Test quarterly report data
        result_q = data_manager.get_financial_data(symbol="000001.SZ", report_type="quarterly")
        assert result_q is not None

    def test_get_stock_basic_info_contract(self, data_manager: MockDataManager) -> None:
        """Test get stock basic info contract"""
        # Test single stock
        result = data_manager.get_stock_basic_info(symbol="000001.SZ")
        assert result is not None
        assert isinstance(result, dict)
        assert "symbol" in result
        assert "name" in result

        # Test all stocks
        result_all = data_manager.get_stock_basic_info()
        assert result_all is not None
        assert isinstance(result_all, pd.DataFrame)
        assert "symbol" in result_all.columns
        assert "name" in result_all.columns

    def test_get_trade_calendar_contract(self, data_manager: MockDataManager) -> None:
        """Test get trade calendar contract"""
        result = data_manager.get_trade_calendar(start_date="2023-01-01", end_date="2023-01-31")

        assert result is not None
        assert isinstance(result, pd.DataFrame)
        assert "cal_date" in result.columns
        assert "is_open" in result.columns

    def test_validate_data_contract(self, data_manager: MockDataManager) -> None:
        """Test data validation contract"""
        # Create valid data
        valid_data = pd.DataFrame(
            {"open": [100.0], "high": [105.0], "low": [95.0], "close": [102.0], "volume": [1000000]}
        )

        assert data_manager.validate_data(valid_data, "stock") is True

        # Test invalid data
        invalid_data = pd.DataFrame({"price": [100.0]})
        assert data_manager.validate_data(invalid_data, "stock") is False

        # Test empty data
        empty_data = pd.DataFrame()
        assert data_manager.validate_data(empty_data, "stock") is False

        # Test None
        assert data_manager.validate_data(None, "stock") is False

    def test_clear_cache_contract(self, data_manager: MockDataManager) -> None:
        """Test clear cache contract"""
        # First get some data to populate cache
        data_manager.get_stock_data("000001.SZ", "2023-01-01", "2023-01-10")
        data_manager.get_index_data("000001.SH", "2023-01-01", "2023-01-10")

        # Test clear specific type cache
        result = data_manager.clear_cache(data_type="stock")
        assert result is True

        # Test clear all cache
        result_all = data_manager.clear_cache()
        assert result_all is True

    def test_parameter_flexibility(self, data_manager: MockDataManager) -> None:
        """Test parameter flexibility"""
        # Test kwargs parameter passing
        result = data_manager.get_stock_data(
            symbol="000001.SZ",
            start_date="2023-01-01",
            end_date="2023-01-10",
            adjust="qfq",  # Extra parameter
            source="tushare",  # Extra parameter
        )
        assert result is not None

        # Test kwargs for other methods
        result_idx = data_manager.get_index_data(
            index_code="000001.SH", start_date="2023-01-01", end_date="2023-01-10", source="tushare"
        )
        assert result_idx is not None
