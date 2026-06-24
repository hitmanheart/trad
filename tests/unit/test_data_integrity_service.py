#!/usr/bin/env python3
"""Data integrity service unit tests"""

import unittest
from unittest.mock import Mock, patch

import pandas as pd

from share.interfaces import IGapAnalysisService
from zinfra.interfaces.i_data_integrity_service import (
    IntegrityLevel,
    IntegrityReport,
)
from zinfra.persistence.data_integrity_service import DataIntegrityService


class TestDataIntegrityService(unittest.TestCase):
    """DataIntegrityService unit tests"""

    def setUp(self):
        """Test initialization"""
        self.service = DataIntegrityService(config_manager=Mock())

    def test_init_default_config(self):
        """Test default configuration initialization"""
        self.assertIsNotNone(self.service.config_manager)
        self.assertIsNotNone(self.service.validation_framework)
        self.assertIsNone(self.service.gap_analysis_service)
        self.assertEqual(self.service.default_config["small_file_threshold"], 100)
        self.assertEqual(self.service.default_config["data_quality_threshold"], 0.8)

    def test_check_data_integrity_empty_symbols(self):
        """Test empty stock list"""
        result = self.service.check_data_integrity([], "stock")

        self.assertIsInstance(result, IntegrityReport)
        self.assertEqual(result.symbols, [])
        self.assertEqual(result.data_type, "stock")
        self.assertEqual(len(result.issues), 0)
        self.assertEqual(result.summary["total_issues"], 0)
        self.assertEqual(result.summary["error_count"], 0)

    @patch("os.path.exists")
    @patch("pandas.read_csv")
    @patch("os.listdir")
    def test_check_data_integrity_valid_data(self, mock_listdir, mock_read_csv, mock_exists):
        """Test valid data files"""
        # Mock file exists
        mock_exists.return_value = True
        mock_listdir.return_value = ["AAPL_2023.csv"]

        # Create valid test data
        test_data = pd.DataFrame(
            {
                "date": ["2023-01-01", "2023-01-02"],
                "open": [100.0, 101.0],
                "high": [102.0, 103.0],
                "low": [99.0, 100.0],
                "close": [101.0, 102.0],
                "volume": [1000, 1100],
            }
        )
        mock_read_csv.return_value = test_data

        result = self.service.check_data_integrity(["AAPL"], "stock", data_dir="test_data")

        self.assertIsInstance(result, IntegrityReport)
        self.assertEqual(result.symbols, ["AAPL"])
        self.assertEqual(result.data_type, "stock")
        self.assertEqual(len(result.issues), 0)
        self.assertEqual(result.summary["total_issues"], 0)

    @patch("os.path.exists")
    @patch("pandas.read_csv")
    @patch("os.listdir")
    def test_check_data_integrity_empty_data(self, mock_listdir, mock_read_csv, mock_exists):
        """Test empty data files"""
        mock_exists.return_value = True
        mock_listdir.return_value = ["AAPL_2023.csv"]
        mock_read_csv.return_value = pd.DataFrame()  # Empty DataFrame

        result = self.service.check_data_integrity(["AAPL"], "stock", data_dir="test_data")

        self.assertEqual(len(result.issues), 1)
        self.assertEqual(result.issues[0].issue_type, "empty_data")
        self.assertEqual(result.issues[0].level, "error")
        self.assertEqual(result.summary["total_issues"], 1)

    @patch("os.path.exists")
    @patch("pandas.read_csv")
    @patch("os.listdir")
    def test_check_data_integrity_missing_columns(self, mock_listdir, mock_read_csv, mock_exists):
        """Test missing required columns"""
        mock_exists.return_value = True
        mock_listdir.return_value = ["AAPL_2023.csv"]

        # Create data missing required columns
        incomplete_data = pd.DataFrame(
            {
                "date": ["2023-01-01"],
                "open": [100.0],
                # Missing high, low, close, volume columns
            }
        )
        mock_read_csv.return_value = incomplete_data

        result = self.service.check_data_integrity(["AAPL"], "stock", data_dir="test_data")

        self.assertGreater(len(result.issues), 0)
        missing_column_issues = [
            issue for issue in result.issues if issue.issue_type == "missing_columns"
        ]
        self.assertGreater(len(missing_column_issues), 0)

    @patch("os.path.exists")
    @patch("pandas.read_csv")
    @patch("os.listdir")
    def test_check_data_integrity_invalid_data_type(self, mock_listdir, mock_read_csv, mock_exists):
        """Test invalid data types"""
        mock_exists.return_value = True
        mock_listdir.return_value = ["AAPL_2023.csv"]

        # Create data with invalid data types
        invalid_data = pd.DataFrame(
            {
                "date": ["2023-01-01"],
                "open": ["not_a_number"],  # Should be numeric type
                "high": [102.0],
                "low": [99.0],
                "close": [101.0],
                "volume": [1000],
            }
        )
        mock_read_csv.return_value = invalid_data

        result = self.service.check_data_integrity(["AAPL"], "stock", data_dir="test_data")

        invalid_type_issues = [
            issue for issue in result.issues if issue.issue_type == "invalid_data_type"
        ]
        self.assertGreater(len(invalid_type_issues), 0)

    @patch("os.path.exists")
    def test_check_data_integrity_file_not_exists(self, mock_exists):
        """Test file does not exist"""
        mock_exists.return_value = False

        result = self.service.check_data_integrity(["AAPL"], "stock", data_dir="test_data")

        # When file doesn't exist, should skip processing without issues
        self.assertEqual(len(result.issues), 0)

    @patch("os.path.exists")
    @patch("pandas.read_csv")
    @patch("os.listdir")
    def test_check_data_integrity_file_read_error(self, mock_listdir, mock_read_csv, mock_exists):
        """Test file read error"""
        mock_exists.return_value = True
        mock_listdir.return_value = ["AAPL_2023.csv"]
        mock_read_csv.side_effect = OSError("File read error")

        result = self.service.check_data_integrity(["AAPL"], "stock", data_dir="test_data")

        self.assertEqual(len(result.issues), 1)
        self.assertEqual(result.issues[0].issue_type, "file_read_error")
        self.assertEqual(result.issues[0].level, "error")

    def test_check_integrity_alias(self):
        """Test check_integrity method alias"""
        # check_integrity should be an alias for check_data_integrity
        with patch.object(self.service, "check_data_integrity") as mock_check:
            mock_check.return_value = Mock(spec=IntegrityReport)

            result = self.service.check_integrity(["AAPL"], "stock")

            mock_check.assert_called_once_with(["AAPL"], "stock", IntegrityLevel.BASIC, None)
            self.assertIsNotNone(result)

    @patch("os.path.exists")
    def test_get_symbol_files(self, mock_exists):
        """Test get stock symbol file list"""
        mock_exists.return_value = True

        with patch("os.listdir") as mock_listdir:
            mock_listdir.return_value = ["AAPL_2023.csv", "AAPL_2023.parquet", "readme.txt"]

            files = self.service._get_symbol_files("AAPL", "test_data")

            expected_files = ["test_data/AAPL/AAPL_2023.csv", "test_data/AAPL/AAPL_2023.parquet"]
            self.assertEqual(files, expected_files)

    def test_get_symbol_files_dir_not_exists(self):
        """Test data directory does not exist"""
        with patch("os.path.exists", return_value=False):
            files = self.service._get_symbol_files("AAPL", "nonexistent_dir")
            self.assertEqual(files, [])

    @patch("zinfra.di.get_container")
    def test_get_data_validator_service_available(self, mock_get_container):
        """Test data validator service available"""
        mock_container = Mock()
        mock_service = Mock()
        mock_container.try_resolve.return_value = mock_service
        mock_get_container.return_value = mock_container

        # Reset service state
        self.service.gap_analysis_service = None

        result = self.service._get_data_validator()

        self.assertEqual(result, mock_service)
        mock_container.try_resolve.assert_called_once_with(IGapAnalysisService)

    @patch("zinfra.di.get_container")
    def test_get_data_validator_service_not_available(self, mock_get_container):
        """Test data validator service not available"""
        mock_container = Mock()
        mock_container.try_resolve.return_value = None
        mock_get_container.return_value = mock_container

        # Reset service state
        self.service.gap_analysis_service = None

        result = self.service._get_data_validator()

        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
