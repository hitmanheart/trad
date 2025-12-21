"""
StockBasicInfoService unit tests
"""

import unittest
from unittest.mock import Mock, patch

import pandas as pd

from zservices.services.i_stock_basic_info_service import StockBasicInfo
from zservices.services.stock_basic_info_service import StockBasicInfoService


class TestStockBasicInfoService(unittest.TestCase):
    """StockBasicInfoService test class"""

    def setUp(self):
        """Test setup"""
        self.service = StockBasicInfoService()

        # Mock data
        self.mock_stock_data = pd.DataFrame(
            {
                "symbol": ["000001.SZ", "000002.SZ", "600000.SH"],
                "name": ["Ping An Bank", "Vanke A", "Pudong Development Bank"],
                "area": ["Shenzhen", "Shenzhen", "Shanghai"],
                "industry": ["Banking", "Real Estate", "Banking"],
                "market": ["Main Board", "Main Board", "Main Board"],
                "list_date": ["19910403", "19910129", "19990910"],
            }
        )

    def tearDown(self):
        """Test cleanup"""
        pass

    @patch("zservices.services.stock_basic_info_service.get_unified_data_manager")
    def test_get_stock_info_success(self, mock_get_manager):
        """Test successful stock info retrieval"""
        # Mock data manager
        mock_manager = Mock()
        mock_get_manager.return_value = mock_manager

        # Mock cache data
        mock_manager.get_cached_data.return_value = self.mock_stock_data

        # Execute test
        result = self.service.get_stock_info("000001.SZ")

        # Verify result
        assert result is not None
        assert isinstance(result, StockBasicInfo)
        assert result.symbol == "000001.SZ"
        assert result.name == "Ping An Bank"

    def test_get_stock_info_not_found(self):
        """Test stock info retrieval for non-existent stock"""
        # Pre-set cache data

        with patch(
            "zservices.services.stock_basic_info_service.get_unified_data_manager"
        ) as mock_get_manager:
            mock_manager = Mock()
            mock_get_manager.return_value = mock_manager
            mock_manager.get_cached_data.return_value = self.mock_stock_data

            # Execute test
            result = self.service.get_stock_info("999999.SZ")

            # Verify result
            assert result is None

    @patch("zservices.services.stock_basic_info_service.get_unified_data_manager")
    def test_get_stock_info_cache_miss(self, mock_get_manager):
        """Test stock info retrieval with cache miss"""
        # Mock data manager
        mock_manager = Mock()
        mock_get_manager.return_value = mock_manager

        # Mock cache miss
        mock_manager.get_cached_data.return_value = None

        # Mock data loader
        with patch("zservices.services.stock_basic_info_service.DataLoader") as mock_loader_class:
            mock_loader = Mock()
            mock_loader_class.return_value = mock_loader
            mock_loader.get_stock_basic.return_value = self.mock_stock_data

            # Execute test
            result = self.service.get_stock_info("000001.SZ")

            # Verify result
            assert result is not None
            assert isinstance(result, StockBasicInfo)
            assert result.symbol == "000001.SZ"

    @patch("zservices.services.stock_basic_info_service.get_unified_data_manager")
    def test_get_all_stocks_success(self, mock_get_manager):
        """Test successful retrieval of all stocks"""
        # Mock data manager
        mock_manager = Mock()
        mock_get_manager.return_value = mock_manager
        mock_manager.get_cached_data.return_value = self.mock_stock_data

        # Execute test
        result = self.service.get_all_stocks()

        # Verify result
        assert result is not None
        assert len(result) == 3
        assert isinstance(result, pd.DataFrame)
        assert "symbol" in result.columns

    @patch("zservices.services.stock_basic_info_service.get_unified_data_manager")
    def test_get_all_stocks_cache_miss(self, mock_get_manager):
        """Test retrieval of all stocks with cache miss"""
        # Mock data manager
        mock_manager = Mock()
        mock_get_manager.return_value = mock_manager
        mock_manager.get_cached_data.return_value = None

        # Mock data loader
        with patch("zservices.services.stock_basic_info_service.DataLoader") as mock_loader_class:
            mock_loader = Mock()
            mock_loader_class.return_value = mock_loader
            mock_loader.get_stock_basic.return_value = self.mock_stock_data

            # Execute test
            result = self.service.get_all_stocks()

            # Verify result
            assert result is not None
            assert isinstance(result, pd.DataFrame)
            assert len(result) == 3

    @patch("zservices.services.stock_basic_info_service.get_unified_data_manager")
    def test_error_handling(self, mock_get_manager):
        """Test error handling"""
        # Mock data manager to raise exception
        mock_manager = Mock()
        mock_get_manager.return_value = mock_manager
        mock_manager.get_cached_data.side_effect = Exception("Database error")

        # Execute test
        result = self.service.get_stock_info("000001.SZ")

        # Verify result - should handle error gracefully
        assert result is None

    def test_stock_basic_info_model(self):
        """Test StockBasicInfo model"""
        # Create model instance
        stock = StockBasicInfo(
            symbol="000001.SZ",
            name="Ping An Bank",
            exchange="SZSE",
            list_date="19910403",
            delist_date=None,
            status="L",
        )

        # Verify model attributes
        assert stock.symbol == "000001.SZ"
        assert stock.name == "Ping An Bank"
        assert stock.exchange == "SZSE"
        assert stock.list_date == "19910403"
        assert stock.delist_date is None
        assert stock.status == "L"

    def test_stock_basic_info_model_defaults(self):
        """Test StockBasicInfo model with default values"""
        # Create model instance with minimal data
        stock = StockBasicInfo(symbol="000001.SZ", name="Ping An Bank", exchange="SZSE")

        # Verify required attributes
        assert stock.symbol == "000001.SZ"
        assert stock.name == "Ping An Bank"
        assert stock.exchange == "SZSE"

        # Verify optional attributes have defaults
        assert hasattr(stock, "list_date")
        assert hasattr(stock, "delist_date")
        assert hasattr(stock, "status")

    @patch("zservices.services.stock_basic_info_service.get_unified_data_manager")
    def test_cache_key_generation(self, mock_get_manager):
        """Test cache key generation"""
        # Mock data manager
        mock_manager = Mock()
        mock_get_manager.return_value = mock_manager
        mock_manager.get_cached_data.return_value = self.mock_stock_data

        # Execute test
        self.service.get_stock_info("000001.SZ")

        # Verify cache key was used correctly
        expected_cache_key = "all_stocks__L"
        mock_manager.get_cached_data.assert_called_with(expected_cache_key)

    @patch("zservices.services.stock_basic_info_service.get_unified_data_manager")
    def test_empty_data_handling(self, mock_get_manager):
        """Test handling of empty data"""
        # Mock data manager
        mock_manager = Mock()
        mock_get_manager.return_value = mock_manager
        mock_manager.get_cached_data.return_value = pd.DataFrame()

        # Execute test
        result = self.service.get_all_stocks()

        # Verify result
        assert isinstance(result, pd.DataFrame)
        assert result.empty


if __name__ == "__main__":
    unittest.main()
