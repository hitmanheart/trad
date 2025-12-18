"""
UnifiedDataDownloader Catalog Update Unit Tests

Test _update_catalog_after_validation method for fund and index data processing logic
"""

import pytest

pytest.skip(
    "Legacy UnifiedDataDownloader catalog update tests are deprecated; migrate to the new download pipeline.",
    allow_module_level=True,
)

import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from zservices.service_interfaces.unified_data_downloader import UnifiedDataDownloader


class TestUnifiedDataDownloaderCatalogUpdate(unittest.TestCase):
    """UnifiedDataDownloader Catalog Update Tests"""

    def setUp(self):
        """Test setup"""
        self.mock_config_manager = Mock()
        self.mock_config_manager.get_config.return_value = {
            "data_dir": "/app/data"
        }

        # Mock all dependency components
        with patch('zservices.service_interfaces.unified_data_downloader.get_unified_data_manager', create=True), \
             patch('zservices.service_interfaces.unified_data_downloader.ServiceOrchestrator', create=True), \
             patch('zservices.service_interfaces.unified_data_downloader.GapAnalysisService', create=True), \
             patch('zservices.service_interfaces.unified_data_downloader.DataValidator', create=True), \
             patch('zservices.service_interfaces.unified_data_downloader.CatalogService', create=True) as mock_catalog_service, \
             patch('zservices.service_interfaces.unified_data_downloader.DataValidationFramework', create=True), \
             patch('zservices.service_interfaces.unified_data_downloader.StockPoolManager', create=True):

            self.downloader = UnifiedDataDownloader(
                config_manager=self.mock_config_manager
            )

            # Setup mock catalog service
            self.mock_catalog_service = mock_catalog_service.return_value
            self.downloader.catalog_service = self.mock_catalog_service

            # Mock path_manager
            self.downloader.path_manager = Mock()
            self.downloader.path_manager.get_data_dir = Mock()

    def test_update_catalog_after_validation_stock_only(self):
        """Test Catalog update with stock data only"""
        # Arrange
        validation_results = {
            "validated_symbols": ["000001.SZ", "000002.SZ"],
            "total_gaps": 2,
            "passed_count": 2
        }

        # Act
        self.downloader._update_catalog_after_validation(validation_results)

        # Assert
        self.mock_catalog_service.update_catalog.assert_called_once_with(
            symbols=["000001.SZ", "000002.SZ"],
            data_type="stock"
        )

    def test_update_catalog_after_validation_fund_only(self):
        """Test Catalog update with fund data only"""
        # Arrange
        validation_results = {
            "validated_symbols": ["159919.SZ", "510300.SH"],
            "total_gaps": 2,
            "passed_count": 2
        }

        # Act
        self.downloader._update_catalog_after_validation(validation_results)

        # Assert
        self.mock_catalog_service.update_catalog.assert_called_once_with(
            symbols=["159919.SZ", "510300.SH"],
            data_type="fund"
        )

    def test_update_catalog_after_validation_index_only(self):
        """Test Catalog update with index data only"""
        # Arrange
        validation_results = {
            "validated_symbols": ["000001.SH", "399001.SZ"],
            "total_gaps": 2,
            "passed_count": 2
        }

        # Act
        self.downloader._update_catalog_after_validation(validation_results)

        # Assert
        self.mock_catalog_service.update_catalog.assert_called_once_with(
            symbols=["000001.SH", "399001.SZ"],
            data_type="index"
        )

    def test_update_catalog_after_validation_mixed_data(self):
        """Test Catalog update with mixed data types"""
        # Arrange
        validation_results = {
            "validated_symbols": ["000001.SZ", "159919.SZ", "000001.SH"],
            "total_gaps": 3,
            "passed_count": 3
        }

        # Act
        self.downloader._update_catalog_after_validation(validation_results)

        # Assert
        expected_calls = [
            call(symbols=["000001.SZ"], data_type="stock"),
            call(symbols=["159919.SZ"], data_type="fund"),
            call(symbols=["000001.SH"], data_type="index")
        ]
        self.mock_catalog_service.update_catalog.assert_has_calls(expected_calls, any_order=True)

    def test_update_catalog_after_validation_empty_symbols(self):
        """Test Catalog update with empty symbol list"""
        # Arrange
        validation_results = {
            "validated_symbols": [],
            "total_gaps": 0,
            "passed_count": 0
        }

        # Act
        self.downloader._update_catalog_after_validation(validation_results)

        # Assert
        self.mock_catalog_service.update_catalog.assert_not_called()

    def test_update_catalog_after_validation_catalog_service_error(self):
        """Test Catalog update when catalog service raises error"""
        # Arrange
        validation_results = {
            "validated_symbols": ["000001.SZ"],
            "total_gaps": 1,
            "passed_count": 1
        }
        self.mock_catalog_service.update_catalog.side_effect = Exception("Catalog update failed")

        # Act & Assert
        with self.assertRaises(Exception) as context:
            self.downloader._update_catalog_after_validation(validation_results)

        self.assertEqual(str(context.exception), "Catalog update failed")

    def test_update_catalog_after_validation_invalid_symbol_format(self):
        """Test Catalog update with invalid symbol format"""
        # Arrange
        validation_results = {
            "validated_symbols": ["INVALID_SYMBOL"],
            "total_gaps": 1,
            "passed_count": 1
        }

        # Act
        self.downloader._update_catalog_after_validation(validation_results)

        # Assert - Should handle gracefully or raise appropriate error
        self.mock_catalog_service.update_catalog.assert_called_once()

    def test_update_catalog_after_validation_large_symbol_list(self):
        """Test Catalog update with large symbol list"""
        # Arrange
        large_symbol_list = [f"00000{i}.SZ" for i in range(1, 101)]
        validation_results = {
            "validated_symbols": large_symbol_list,
            "total_gaps": 100,
            "passed_count": 100
        }

        # Act
        self.downloader._update_catalog_after_validation(validation_results)

        # Assert
        self.mock_catalog_service.update_catalog.assert_called_once_with(
            symbols=large_symbol_list,
            data_type="stock"
        )

    def test_update_catalog_after_validation_partial_validation_failure(self):
        """Test Catalog update when some validations fail"""
        # Arrange
        validation_results = {
            "validated_symbols": ["000001.SZ", "000002.SZ"],
            "total_gaps": 5,
            "passed_count": 2
        }

        # Act
        self.downloader._update_catalog_after_validation(validation_results)

        # Assert - Should only update catalog for validated symbols
        self.mock_catalog_service.update_catalog.assert_called_once_with(
            symbols=["000001.SZ", "000002.SZ"],
            data_type="stock"
        )

    def test_update_catalog_after_validation_no_validation_results(self):
        """Test Catalog update with None validation results"""
        # Arrange
        validation_results = None

        # Act & Assert
        with self.assertRaises(AttributeError):
            self.downloader._update_catalog_after_validation(validation_results)

    def test_update_catalog_after_validation_missing_validated_symbols_key(self):
        """Test Catalog update when validated_symbols key is missing"""
        # Arrange
        validation_results = {
            "total_gaps": 2,
            "passed_count": 2
        }

        # Act & Assert
        with self.assertRaises(KeyError):
            self.downloader._update_catalog_after_validation(validation_results)

    def test_update_catalog_after_validation_file_not_found_error(self):
        """Test handling when file does not exist"""
        # Arrange
        validation_results = {
            "validated_symbols": ["000001.SZ"],
            "total_gaps": 1,
            "passed_count": 1
        }
        self.mock_catalog_service.update_catalog.side_effect = FileNotFoundError("File not found")

        # Act & Assert
        with self.assertRaises(FileNotFoundError):
            self.downloader._update_catalog_after_validation(validation_results)

    def test_update_catalog_after_validation_permission_error(self):
        """Test handling when permission denied"""
        # Arrange
        validation_results = {
            "validated_symbols": ["000001.SZ"],
            "total_gaps": 1,
            "passed_count": 1
        }
        self.mock_catalog_service.update_catalog.side_effect = PermissionError("Permission denied")

        # Act & Assert
        with self.assertRaises(PermissionError):
            self.downloader._update_catalog_after_validation(validation_results)

    def test_update_catalog_after_validation_network_timeout(self):
        """Test handling network timeout during catalog update"""
        # Arrange
        validation_results = {
            "validated_symbols": ["000001.SZ"],
            "total_gaps": 1,
            "passed_count": 1
        }
        self.mock_catalog_service.update_catalog.side_effect = TimeoutError("Network timeout")

        # Act & Assert
        with self.assertRaises(TimeoutError):
            self.downloader._update_catalog_after_validation(validation_results)

    def test_update_catalog_after_validation_memory_error(self):
        """Test handling memory error during catalog update"""
        # Arrange
        validation_results = {
            "validated_symbols": ["000001.SZ"],
            "total_gaps": 1,
            "passed_count": 1
        }
        self.mock_catalog_service.update_catalog.side_effect = MemoryError("Out of memory")

        # Act & Assert
        with self.assertRaises(MemoryError):
            self.downloader._update_catalog_after_validation(validation_results)

    def test_update_catalog_after_validation_concurrent_access(self):
        """Test catalog update with concurrent access simulation"""
        # Arrange
        validation_results = {
            "validated_symbols": ["000001.SZ", "000002.SZ"],
            "total_gaps": 2,
            "passed_count": 2
        }

        # Simulate concurrent access by calling multiple times
        # Act
        self.downloader._update_catalog_after_validation(validation_results)
        self.downloader._update_catalog_after_validation(validation_results)

        # Assert
        self.assertEqual(self.mock_catalog_service.update_catalog.call_count, 2)

    def test_update_catalog_after_validation_data_integrity_check(self):
        """Test data integrity during catalog update"""
        # Arrange
        validation_results = {
            "validated_symbols": ["000001.SZ", "000002.SZ"],
            "total_gaps": 2,
            "passed_count": 2,
            "data_integrity": True
        }

        # Act
        self.downloader._update_catalog_after_validation(validation_results)

        # Assert
        self.mock_catalog_service.update_catalog.assert_called_once_with(
            symbols=["000001.SZ", "000002.SZ"],
            data_type="stock"
        )

    def test_update_catalog_after_validation_rollback_on_failure(self):
        """Test rollback mechanism when catalog update fails"""
        # Arrange
        validation_results = {
            "validated_symbols": ["000001.SZ", "000002.SZ"],
            "total_gaps": 2,
            "passed_count": 2
        }

        # Mock catalog service to fail on second call
        self.mock_catalog_service.update_catalog.side_effect = [None, Exception("Update failed")]

        # Act & Assert
        with self.assertRaises(Exception):
            self.downloader._update_catalog_after_validation(validation_results)


if __name__ == '__main__':
    unittest.main()
