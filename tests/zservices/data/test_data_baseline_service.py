import unittest
from datetime import datetime
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import Mock, patch

from bootstrap_app_services import register_di_lifecycle_services
from share.types import DataType
from zinfra.di.container import Container
from zservices.data.data_baseline_service import (
    DataBaseline,
    DataBaselineService,
    StockLifecycle,
    StockStatus,
    get_data_baseline_service,
    resolve_data_baseline_service,
    set_data_baseline_service,
)


class TestDataBaselineService(unittest.TestCase):
    """DataBaselineService test class"""

    def test_singleton_instance(self) -> None:
        """Facade delegates to the composition-root singleton."""
        register_di_lifecycle_services(Container())
        service1 = get_data_baseline_service()
        service2 = get_data_baseline_service()
        assert service1 is service2

    def test_set_custom_service(self) -> None:
        """Test-only hook configures an explicit provider."""
        set_data_baseline_service(cast(Any, None))
        custom_service = DataBaselineService()
        try:
            set_data_baseline_service(custom_service)
            service3 = get_data_baseline_service()
            assert service3 is custom_service
        finally:
            set_data_baseline_service(None)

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

    def test_resolve_data_baseline_service_uses_composition_root_facade(self) -> None:
        """Resolver uses the configured composition-root provider as final fallback."""
        register_di_lifecycle_services(Container())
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

    @patch("zservices.data.data_baseline_service.audit_logger.log")
    def test_calculate_baseline_with_isolated_lifecycle_inputs(self, mock_audit_log: Mock) -> None:
        """基准计算应基于注入的生命周期与交易日生成可缓存结果。"""
        service = DataBaselineService.__new__(DataBaselineService)
        service.logger = Mock()
        service._baseline_cache = Mock()
        service._baseline_cache.get_result.return_value = None
        service._baseline_cache.set_result.return_value = True
        stocks = {
            "000001.SZ": StockLifecycle(
                symbol="000001.SZ",
                name="Ping An Bank",
                list_date="2020-01-01",
                delist_date=None,
                status=StockStatus.LISTED,
                exchange="SZSE",
            )
        }

        with (
            patch.object(service, "_get_stock_pool_version", return_value="unit-v1"),
            patch.object(service, "_get_all_stocks_with_lifecycle", return_value=stocks),
            patch.object(service, "_get_trading_days", return_value=["2023-01-02", "2023-01-03"]),
        ):
            baseline = service.calculate_baseline(
                data_type=DataType.STOCK,
                start_date="2023-01-01",
                end_date="2023-01-03",
                trace_id="test_trace_id",
            )

        assert baseline.total_stocks == 1
        assert baseline.active_stocks == 1
        assert baseline.expected_records == 2
        assert baseline.stock_details["000001.SZ"]["active_trading_days"] == 2
        service._baseline_cache.set_result.assert_called_once()
        assert mock_audit_log.call_count >= 2


if __name__ == "__main__":
    unittest.main()
