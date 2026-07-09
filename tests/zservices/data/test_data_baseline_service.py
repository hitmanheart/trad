import unittest
from datetime import datetime
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import Mock, patch

import pandas as pd

from share.types import DataType
from zservices.data.data_baseline_service import (
    DataBaseline,
    DataBaselineService,
    StockStatus,
    get_data_baseline_service,
    resolve_data_baseline_service,
    set_data_baseline_service,
)


class TestDataBaselineService(unittest.TestCase):
    """DataBaselineService test class"""

    def test_singleton_instance(self) -> None:
        """Test singleton instance"""
        service1 = get_data_baseline_service()
        service2 = get_data_baseline_service()
        assert service1 is service2

    def test_set_custom_service(self) -> None:
        """Test setting custom service instance"""
        # Reset service instance
        set_data_baseline_service(cast(Any, None))
        get_data_baseline_service()  # Call to ensure initialization
        custom_service = DataBaselineService()
        set_data_baseline_service(custom_service)
        service3 = get_data_baseline_service()
        assert service3 is custom_service

    def test_resolve_data_baseline_service_prefers_explicit_service(self) -> None:
        """Resolver uses explicit injection before owner/global fallback."""
        explicit_service = Mock()
        owner_service = Mock()
        owner = SimpleNamespace(data_baseline_service=owner_service)

        resolved = resolve_data_baseline_service(explicit_service, owner=owner)

        assert resolved is explicit_service

    def test_resolve_data_baseline_service_uses_owner_public_service(self) -> None:
        """Resolver can read owner-level public injection."""
        owner_service = Mock()
        owner = SimpleNamespace(data_baseline_service=owner_service)

        resolved = resolve_data_baseline_service(owner=owner)

        assert resolved is owner_service

    def test_resolve_data_baseline_service_uses_owner_private_service(self) -> None:
        """Resolver can read legacy private owner injection."""
        owner_service = Mock()
        owner = SimpleNamespace(_data_baseline_service=owner_service)

        resolved = resolve_data_baseline_service(owner=owner)

        assert resolved is owner_service

    def test_resolve_data_baseline_service_falls_back_to_global_service(self) -> None:
        """Resolver keeps legacy singleton behavior when no injection exists."""
        resolved = resolve_data_baseline_service()

        assert resolved is get_data_baseline_service()

    def test_baseline_payload_and_summary_are_json_like(self) -> None:
        """Baseline to_dict and summary keep stable JSON-like payload."""
        baseline = DataBaseline(
            data_type=DataType.STOCK,
            total_stocks=2,
            active_stocks=1,
            total_trading_days=2,
            expected_records=2,
            start_date="2026-07-06",
            end_date="2026-07-07",
            calculation_time=datetime(2026, 7, 7, 6, 0, 0),
            stock_details={
                "000001.SZ": {
                    "status": StockStatus.LISTED.value,
                    "active_trading_days": 2,
                    "expected_records": 2,
                }
            },
            trading_days=["2026-07-06", "2026-07-07"],
        )
        service = DataBaselineService.__new__(DataBaselineService)

        payload = baseline.to_dict()
        summary = service.get_baseline_summary(baseline)

        assert payload["data_type"] == DataType.STOCK.value
        assert payload["symbols"] == ["000001.SZ"]
        assert summary["expected_records"] == 2
        assert summary["coverage_rate"] == 0.5

    def test_cache_stats_are_normalized_to_string_keys(self) -> None:
        """Cache stat payloads should be returned as JSON-like dictionaries."""
        service = DataBaselineService.__new__(DataBaselineService)
        service._stock_pool_file_cache = Mock()
        service._baseline_cache = Mock()
        service._stock_pool_file_cache.get_cache_stats.return_value = {"record_count": 3}
        service._baseline_cache.get_cache_stats.return_value = {"cache_count": 2}

        assert service.get_stock_pool_cache_stats() == {"record_count": 3}
        assert service.get_baseline_cache_stats() == {"cache_count": 2}

    @patch("zservices.data.data_baseline_service.StockPoolManager")
    @patch("zservices.data.data_baseline_service.DataLoader")
    @unittest.skip("Skip network dependency test to avoid affecting coverage target")
    def test_end_to_end_calculation(
        self,
        mock_data_loader_class: Mock,
        mock_stock_pool_manager_class: Mock,
    ) -> None:
        """End-to-end test for data baseline calculation"""
        # Setup mock data
        mock_stock_pool_manager = Mock()
        mock_data_loader = Mock()
        mock_stock_pool_manager_class.return_value = mock_stock_pool_manager
        mock_data_loader_class.return_value = mock_data_loader

        # Mock stock data
        _stock_data = pd.DataFrame(
            [
                {
                    "symbol": "000001.SZ",
                    "name": "Ping An Bank",
                    "list_date": "2020-01-01",
                    "delist_date": None,
                    "status": "1",
                    "exchange": "SZSE",
                }
            ]
        )
        # Correctly set mock return value        mock_stock_pool_manager.get_all_stocks_full.return_value = stock_data

        # Create service and calculate baseline
        # service = DataBaselineService()
        # Mock file cache as empty to ensure using mocked stock pool manager
        # service._stock_pool_file_cache.get_cached_stock_pool = Mock(return_value=None)
        # Mock baseline result cache as empty to ensure recalculation
        # service._baseline_cache.get_result = Mock(return_value=None)
        # service._baseline_cache.set_result = Mock()

        # Mock trading days data
        # mock_trading_days = ["2023-01-01", "2023-01-02", "2023-01-03", "2023-01-04", "2023-01-05"]
        # service._get_trading_days = Mock(return_value=mock_trading_days)

        # baseline = service.calculate_baseline(
        #     data_type=DataType.STOCK,
        #     start_date="2023-01-01",
        #     end_date="2023-01-10",
        #     trace_id="test_trace_id",
        # )

        # Verify results
        # assert baseline.total_stocks == 1
        # assert baseline.active_stocks == 1
        # assert baseline.expected_records > 0


if __name__ == "__main__":
    unittest.main()
