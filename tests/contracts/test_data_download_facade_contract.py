"""DataDownloadFacade contract tests.

This suite validates the minimal contract exposed by:
`zservices.data.download_facade.DataDownloadFacade`.

It avoids asserting legacy-only behaviors from the removed shim/legacy downloader.
"""

from __future__ import annotations

import unittest
from unittest.mock import Mock, patch

from share.types import DataType
from zservices.data.download_facade import DataDownloadFacade


class TestDataDownloadFacadeContract(unittest.TestCase):
    def setUp(self) -> None:
        self.facade = DataDownloadFacade()

    def test_exposes_minimum_methods(self) -> None:
        self.assertTrue(callable(getattr(self.facade, "download_stock_data", None)))
        self.assertTrue(callable(getattr(self.facade, "analyze_data_gaps", None)))
        self.assertTrue(callable(getattr(self.facade, "get_service", None)))

    def test_download_stock_data_dry_run_has_expected_shape(self) -> None:
        fake_gap = Mock()
        fake_gap.symbol = "000001.SZ"
        fake_gap.start_date = "2025-01-01"
        fake_gap.end_date = "2025-01-02"
        fake_gap.gap_days = 1

        fake_gaps = Mock()
        fake_gaps.data_type = DataType.STOCK
        fake_gaps.symbols = ["000001.SZ"]
        fake_gaps.gaps = [fake_gap]
        fake_gaps.total_gaps = 1
        fake_gaps.estimated_time_minutes = 0.1
        fake_gaps.estimated_volume_mb = 1.0
        fake_gaps.diagnosis = {"status": "ok"}

        with patch(
            "zservices.data.unified_download_service.UnifiedDataDownloadService.analyze_gaps"
        ) as mock_analyze:
            mock_analyze.return_value = fake_gaps
            result = self.facade.download_stock_data(
                symbols=["000001.SZ"],
                use_full_market=False,
                dry_run=True,
                trace_id="t1",
            )

        self.assertEqual(result["status"], "dry_run")
        self.assertIn("gaps", result)
        self.assertIn("diagnosis", result)
        self.assertEqual(result["total_symbols"], 1)

    def test_analyze_data_gaps_delegates_to_service(self) -> None:
        fake_gap = Mock()
        fake_gap.symbol = "000001.SZ"
        fake_gap.start_date = "2025-01-01"
        fake_gap.end_date = "2025-01-02"
        fake_gap.gap_days = 1
        fake_gap.metadata = {}

        fake_gaps = Mock()
        fake_gaps.data_type = DataType.STOCK
        fake_gaps.symbols = ["000001.SZ"]
        fake_gaps.gaps = [fake_gap]
        fake_gaps.total_gaps = 1
        fake_gaps.estimated_time_minutes = 0.1
        fake_gaps.estimated_volume_mb = 1.0
        fake_gaps.diagnosis = {"status": "ok"}
        fake_gaps.trace_id = "t2"

        with patch(
            "zservices.data.unified_download_service.UnifiedDataDownloadService.analyze_gaps"
        ) as mock_analyze:
            mock_analyze.return_value = fake_gaps
            result = self.facade.analyze_data_gaps(
                data_type=DataType.STOCK,
                symbols=["000001.SZ"],
                use_full_market=False,
                trace_id="t2",
            )

        self.assertEqual(result["total_symbols"], 1)
        self.assertEqual(result["total_gaps"], 1)
        self.assertEqual(result["trace_id"], "t2")

    def test_get_service_returns_instance(self) -> None:
        service = self.facade.get_service()
        self.assertIsNotNone(service)
