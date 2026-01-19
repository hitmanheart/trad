"""
UnifiedDataManager test cases

Test coverage:
1. Initialization and configuration management
2. Data loading functionality (stocks, funds, indices)
3. Cache management mechanism
4. Technical indicator integration
5. Batch data processing
6. Error handling and boundary conditions
7. Backward compatibility interfaces
"""

import os
import tempfile
import unittest
from unittest.mock import Mock, patch

import pandas as pd

from zinfra.persistence.unified_data_manager import UnifiedDataManager, get_unified_data_manager


class TestUnifiedDataManager(unittest.TestCase):
    """UnifiedDataManager core functionality tests"""

    def setUp(self):
        """Test setup"""
        # Create temporary directory for testing
        self.temp_dir = tempfile.mkdtemp()
        self.test_cache_dir = os.path.join(self.temp_dir, "cache")
        self.test_data_dir = os.path.join(self.temp_dir, "data")

        # Create directories
        os.makedirs(self.test_cache_dir, exist_ok=True)
        os.makedirs(self.test_data_dir, exist_ok=True)

        # Test configuration
        self.test_config = {
            "cache_dir": self.test_cache_dir,
            "data_dir": self.test_data_dir,
            "cache_enabled": True,
            "cache_ttl": 3600,
            "max_cache_size": 100,
        }

        # Sample test data
        self.sample_stock_data = pd.DataFrame(
            {
                "date": pd.date_range("2023-01-01", periods=10),
                "open": [100.0, 101.0, 102.0, 103.0, 104.0, 105.0, 106.0, 107.0, 108.0, 109.0],
                "high": [101.0, 102.0, 103.0, 104.0, 105.0, 106.0, 107.0, 108.0, 109.0, 110.0],
                "low": [99.0, 100.0, 101.0, 102.0, 103.0, 104.0, 105.0, 106.0, 107.0, 108.0],
                "close": [100.5, 101.5, 102.5, 103.5, 104.5, 105.5, 106.5, 107.5, 108.5, 109.5],
                "volume": [1000, 1100, 1200, 1300, 1400, 1500, 1600, 1700, 1800, 1900],
            }
        )

    def tearDown(self):
        """Test cleanup"""
        import shutil

        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir)

    def test_manager_initialization(self):
        """Test manager initialization"""
        # Test default initialization
        manager = UnifiedDataManager()
        self.assertIsNotNone(manager)

        # Test initialization with config
        manager = UnifiedDataManager(config=self.test_config)
        self.assertIsNotNone(manager)
        self.assertEqual(manager.config.get("cache_dir"), self.test_cache_dir)

    def test_singleton_pattern(self):
        """Test singleton pattern implementation"""
        manager1 = get_unified_data_manager()
        manager2 = get_unified_data_manager()
        self.assertIs(manager1, manager2)

    def test_cache_management(self):
        """Test cache management functionality"""
        manager = UnifiedDataManager(config=self.test_config)

        # Test cache key generation
        cache_key = manager._generate_cache_key("stock", "AAPL", "2023-01-01", "2023-12-31")
        self.assertIsInstance(cache_key, str)
        self.assertIn("stock", cache_key)
        self.assertIn("AAPL", cache_key)

        # Test cache operations
        test_data = {"test": "data"}
        manager._set_cache(cache_key, test_data)
        cached_data = manager._get_cache(cache_key)
        self.assertEqual(cached_data, test_data)

    @patch("zinfra.persistence.unified_data_manager.StockDataLoader")
    def test_stock_data_loading(self, mock_loader_class):
        """Test stock data loading functionality"""
        # Setup mock
        mock_loader = Mock()
        mock_loader.load_data.return_value = self.sample_stock_data
        mock_loader_class.return_value = mock_loader

        manager = UnifiedDataManager(config=self.test_config)

        # Test stock data loading
        result = manager.load_stock_data("AAPL", "2023-01-01", "2023-12-31")

        self.assertIsInstance(result, pd.DataFrame)
        self.assertEqual(len(result), 10)
        mock_loader.load_data.assert_called_once()

    @patch("zinfra.persistence.unified_data_manager.FundDataLoader")
    def test_fund_data_loading(self, mock_loader_class):
        """Test fund data loading functionality"""
        # Setup mock
        mock_loader = Mock()
        mock_loader.load_data.return_value = self.sample_stock_data
        mock_loader_class.return_value = mock_loader

        manager = UnifiedDataManager(config=self.test_config)

        # Test fund data loading
        result = manager.load_fund_data("000001", "2023-01-01", "2023-12-31")

        self.assertIsInstance(result, pd.DataFrame)
        mock_loader.load_data.assert_called_once()

    @patch("zinfra.persistence.unified_data_manager.IndexDataLoader")
    def test_index_data_loading(self, mock_loader_class):
        """Test index data loading functionality"""
        # Setup mock
        mock_loader = Mock()
        mock_loader.load_data.return_value = self.sample_stock_data
        mock_loader_class.return_value = mock_loader

        manager = UnifiedDataManager(config=self.test_config)

        # Test index data loading
        result = manager.load_index_data("000001.SH", "2023-01-01", "2023-12-31")

        self.assertIsInstance(result, pd.DataFrame)
        mock_loader.load_data.assert_called_once()

    def test_batch_data_loading(self):
        """Test batch data loading functionality"""
        manager = UnifiedDataManager(config=self.test_config)

        # Mock the individual loading methods
        with patch.object(manager, "load_stock_data", return_value=self.sample_stock_data):
            symbols = ["AAPL", "GOOGL", "MSFT"]
            results = manager.load_batch_stock_data(symbols, "2023-01-01", "2023-12-31")

            self.assertIsInstance(results, dict)
            self.assertEqual(len(results), 3)
            for symbol in symbols:
                self.assertIn(symbol, results)
                self.assertIsInstance(results[symbol], pd.DataFrame)

    def test_technical_indicators(self):
        """Test technical indicators calculation"""
        manager = UnifiedDataManager(config=self.test_config)

        # Test SMA calculation
        sma_result = manager.calculate_sma(self.sample_stock_data, period=5)
        self.assertIsInstance(sma_result, pd.Series)

        # Test EMA calculation
        ema_result = manager.calculate_ema(self.sample_stock_data, period=5)
        self.assertIsInstance(ema_result, pd.Series)

        # Test RSI calculation
        rsi_result = manager.calculate_rsi(self.sample_stock_data, period=14)
        self.assertIsInstance(rsi_result, pd.Series)

    def test_data_validation(self):
        """Test data validation functionality"""
        manager = UnifiedDataManager(config=self.test_config)

        # Test valid data
        is_valid = manager.validate_data(self.sample_stock_data)
        self.assertTrue(is_valid)

        # Test invalid data (missing required columns)
        invalid_data = pd.DataFrame({"date": [1, 2, 3], "price": [100, 101, 102]})
        is_valid = manager.validate_data(invalid_data)
        self.assertFalse(is_valid)

    def test_error_handling(self):
        """Test error handling scenarios"""
        manager = UnifiedDataManager(config=self.test_config)

        # Test handling of invalid symbol
        with patch.object(manager, "_load_from_source", side_effect=Exception("Data not found")):
            result = manager.load_stock_data("INVALID", "2023-01-01", "2023-12-31")
            self.assertIsNone(result)

        # Test handling of invalid date range
        result = manager.load_stock_data("AAPL", "2023-12-31", "2023-01-01")
        self.assertIsNone(result)

    def test_cache_expiration(self):
        """Test cache expiration functionality"""
        config_with_short_ttl = self.test_config.copy()
        config_with_short_ttl["cache_ttl"] = 1  # 1 second TTL

        manager = UnifiedDataManager(config=config_with_short_ttl)

        # Set cache with short TTL
        cache_key = "test_key"
        test_data = {"test": "data"}
        manager._set_cache(cache_key, test_data)

        # Immediately check - should be available
        cached_data = manager._get_cache(cache_key)
        self.assertEqual(cached_data, test_data)

        # Wait for expiration and check again
        import time

        time.sleep(2)
        cached_data = manager._get_cache(cache_key)
        self.assertIsNone(cached_data)

    def test_configuration_management(self):
        """Test configuration management"""
        manager = UnifiedDataManager()

        # Test default configuration
        self.assertIsNotNone(manager.config)

        # Test configuration update
        new_config = {"new_setting": "new_value"}
        manager.update_config(new_config)
        self.assertEqual(manager.config.get("new_setting"), "new_value")

    def test_data_export(self):
        """Test data export functionality"""
        manager = UnifiedDataManager(config=self.test_config)

        # Test CSV export
        export_path = os.path.join(self.temp_dir, "test_export.csv")
        manager.export_to_csv(self.sample_stock_data, export_path)
        self.assertTrue(os.path.exists(export_path))

        # Verify exported data
        imported_data = pd.read_csv(export_path)
        self.assertEqual(len(imported_data), len(self.sample_stock_data))

    def test_data_import(self):
        """Test data import functionality"""
        manager = UnifiedDataManager(config=self.test_config)

        # Create test CSV file
        test_csv_path = os.path.join(self.temp_dir, "test_import.csv")
        self.sample_stock_data.to_csv(test_csv_path, index=False)

        # Test CSV import
        imported_data = manager.import_from_csv(test_csv_path)
        self.assertIsInstance(imported_data, pd.DataFrame)
        self.assertEqual(len(imported_data), len(self.sample_stock_data))

    def test_memory_management(self):
        """Test memory management functionality"""
        manager = UnifiedDataManager(config=self.test_config)

        # Test cache size limit
        for i in range(150):  # Exceed max_cache_size of 100
            cache_key = f"test_key_{i}"
            manager._set_cache(cache_key, {"data": i})

        # Check that cache size is managed
        cache_size = len(manager.cache_metadata)
        self.assertLessEqual(cache_size, self.test_config["max_cache_size"])

    def test_concurrent_access(self):
        """Test concurrent access handling"""
        manager = UnifiedDataManager(config=self.test_config)

        import threading

        results = []

        def worker():
            with patch.object(manager, "load_stock_data", return_value=self.sample_stock_data):
                result = manager.load_stock_data("AAPL", "2023-01-01", "2023-12-31")
                results.append(result)

        # Create multiple threads
        threads = []
        for _ in range(5):
            thread = threading.Thread(target=worker)
            threads.append(thread)
            thread.start()

        # Wait for all threads to complete
        for thread in threads:
            thread.join()

        # Verify results
        self.assertEqual(len(results), 5)
        for result in results:
            self.assertIsInstance(result, pd.DataFrame)

    def test_backward_compatibility(self):
        """Test backward compatibility interfaces"""
        manager = UnifiedDataManager(config=self.test_config)

        # Test legacy method names (if they exist)
        with patch.object(manager, "load_stock_data", return_value=self.sample_stock_data):
            # Test that old method names still work
            if hasattr(manager, "get_stock_data"):
                result = manager.get_stock_data("AAPL", "2023-01-01", "2023-12-31")
                self.assertIsInstance(result, pd.DataFrame)

    def test_data_quality_checks(self):
        """Test data quality validation"""
        manager = UnifiedDataManager(config=self.test_config)

        # Test data with missing values
        data_with_nulls = self.sample_stock_data.copy()
        data_with_nulls.loc[5, "close"] = None

        quality_report = manager.check_data_quality(data_with_nulls)
        self.assertIsInstance(quality_report, dict)
        self.assertIn("missing_values", quality_report)
        self.assertTrue(quality_report["missing_values"] > 0)

    def test_performance_monitoring(self):
        """Test performance monitoring functionality"""
        manager = UnifiedDataManager(config=self.test_config)

        # Test performance metrics collection
        with patch.object(manager, "load_stock_data", return_value=self.sample_stock_data):
            start_time = manager._get_current_time()
            manager.load_stock_data("AAPL", "2023-01-01", "2023-12-31")
            end_time = manager._get_current_time()

            # Verify timing
            self.assertGreater(end_time, start_time)

    def test_data_transformation(self):
        """Test data transformation utilities"""
        manager = UnifiedDataManager(config=self.test_config)

        # Test data normalization
        normalized_data = manager.normalize_data(self.sample_stock_data)
        self.assertIsInstance(normalized_data, pd.DataFrame)

        # Test data aggregation
        aggregated_data = manager.aggregate_data(self.sample_stock_data, freq="W")
        self.assertIsInstance(aggregated_data, pd.DataFrame)

    def test_custom_indicators(self):
        """Test custom technical indicators"""
        manager = UnifiedDataManager(config=self.test_config)

        # Test custom indicator registration
        def custom_indicator(data, period=10):
            return data["close"].rolling(window=period).mean()

        manager.register_custom_indicator("custom_ma", custom_indicator)

        # Test custom indicator calculation
        result = manager.calculate_custom_indicator("custom_ma", self.sample_stock_data, period=5)
        self.assertIsInstance(result, pd.Series)

    def test_data_filtering(self):
        """Test data filtering functionality"""
        manager = UnifiedDataManager(config=self.test_config)

        # Test date range filtering
        filtered_data = manager.filter_by_date_range(
            self.sample_stock_data, start_date="2023-01-03", end_date="2023-01-07"
        )
        self.assertLess(len(filtered_data), len(self.sample_stock_data))

        # Test value filtering
        filtered_data = manager.filter_by_value(
            self.sample_stock_data, column="close", min_value=105.0
        )
        self.assertLess(len(filtered_data), len(self.sample_stock_data))


class TestUnifiedDataManagerIntegration(unittest.TestCase):
    """Integration tests for UnifiedDataManager"""

    def setUp(self):
        """Integration test setup"""
        self.temp_dir = tempfile.mkdtemp()
        self.test_config = {
            "cache_dir": os.path.join(self.temp_dir, "cache"),
            "data_dir": os.path.join(self.temp_dir, "data"),
            "cache_enabled": True,
        }
        os.makedirs(self.test_config["cache_dir"], exist_ok=True)
        os.makedirs(self.test_config["data_dir"], exist_ok=True)

        # Shared sample data for integration tests
        self.sample_integration_data = pd.DataFrame(
            {
                "date": pd.date_range("2023-01-01", periods=20),
                "open": range(100, 120),
                "high": range(101, 121),
                "low": range(99, 119),
                "close": range(100, 120),
                "volume": range(1000, 1020),
            }
        )

    def tearDown(self):
        """Integration test cleanup"""
        import shutil

        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir)

    def test_full_workflow_integration(self):
        """Test complete data workflow integration"""
        manager = UnifiedDataManager(config=self.test_config)

        with patch.object(manager, "_load_from_source", return_value=self.sample_integration_data):
            # Load data
            data = manager.load_stock_data("TEST", "2023-01-01", "2023-01-20")
            self.assertIsNotNone(data)

            # Calculate indicators
            sma = manager.calculate_sma(data, period=5)
            self.assertIsInstance(sma, pd.Series)

            # Export data
            export_path = os.path.join(self.temp_dir, "integration_test.csv")
            manager.export_to_csv(data, export_path)
            self.assertTrue(os.path.exists(export_path))

            # Import data back
            imported_data = manager.import_from_csv(export_path)
            self.assertEqual(len(imported_data), len(data))

    def test_multi_asset_integration(self):
        """Test multi-asset data integration"""
        manager = UnifiedDataManager(config=self.test_config)

        # Use first 10 rows of shared integration data for this test
        sample_data = self.sample_integration_data.head(10)

        with patch.object(manager, "_load_from_source", return_value=sample_data):
            # Load multiple asset types
            stock_data = manager.load_stock_data("AAPL", "2023-01-01", "2023-01-10")
            fund_data = manager.load_fund_data("000001", "2023-01-01", "2023-01-10")
            index_data = manager.load_index_data("000001.SH", "2023-01-01", "2023-01-10")

            # Verify all data loaded successfully
            self.assertIsNotNone(stock_data)
            self.assertIsNotNone(fund_data)
            self.assertIsNotNone(index_data)

            # Verify data structure consistency
            for data in [stock_data, fund_data, index_data]:
                self.assertIn("close", data.columns)
                self.assertIn("volume", data.columns)


if __name__ == "__main__":
    unittest.main()
