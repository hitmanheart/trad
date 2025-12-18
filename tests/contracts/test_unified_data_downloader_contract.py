"""UnifiedDataDownloader shim contract tests.

This suite validates the minimal contract exposed by:
`zservices.service_interfaces.unified_data_downloader.UnifiedDataDownloader`.

It intentionally does not assert legacy-only behaviors from
`zservices.data.unified_data_downloader` (deprecated).
"""

from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

from zservices.service_interfaces.unified_data_downloader import UnifiedDataDownloader


class TestUnifiedDataDownloaderContract(unittest.TestCase):
    def setUp(self) -> None:
        self.mock_config_manager = Mock()
        self.mock_config_manager.get_config.return_value = {"data_dir": "/app/data"}
        self.downloader = UnifiedDataDownloader(config_manager=self.mock_config_manager)

    def test_exposes_minimum_methods(self) -> None:
        self.assertTrue(callable(getattr(self.downloader, "download_stock_data", None)))
        self.assertTrue(callable(getattr(self.downloader, "analyze_data_gaps", None)))
        self.assertTrue(callable(getattr(self.downloader, "get_data_status", None)))
        self.assertTrue(callable(getattr(self.downloader, "stop_current_task", None)))

    def test_download_stock_data_rejects_date_range(self) -> None:
        with self.assertRaises(ValueError):
            self.downloader.download_stock_data(
                symbols=["000001.SZ"], start_date=Mock(), end_date=None,
            )

    def test_analyze_data_gaps_rejects_unknown_type(self) -> None:
        with self.assertRaises(ValueError):
            self.downloader.analyze_data_gaps(data_type="unknown_type")

    def test_analyze_data_gaps_delegates_to_facade(self) -> None:
        with patch("zservices.data.download_facade.DataDownloadFacade.analyze_data_gaps") as mock_call:
            mock_call.return_value = {"ok": True}
            result = self.downloader.analyze_data_gaps(
                symbols=["000001.SZ"], use_full_market=False, data_type="stock",
            )
        self.assertEqual(result, {"ok": True})

    def test_get_data_status_returns_expected_shape(self) -> None:
        with patch("zservices.utils.data_status_checker.DataStatusChecker.check") as mock_check:
            mock_check.return_value = {"file_count": 12, "latest_update": "2025-01-01T00:00:00"}
            status = self.downloader.get_data_status()
        self.assertEqual(status["total_files"], 12)
        self.assertIn("latest_date", status)
