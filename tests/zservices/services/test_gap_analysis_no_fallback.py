# mypy: ignore-errors
#!/usr/bin/env python3
"""Test that GapAnalysisService no longer uses fallback/legacy modes."""

from datetime import timedelta
from unittest.mock import Mock

import pytest

import zservices.data.gap_analysis_service as gap_module
from share.exceptions.core_exceptions import BusinessLogicError
from zservices.data.gap_analysis_service import GapAnalysisService, GapDataType


def _make_service_for_tests() -> GapAnalysisService:
    service = GapAnalysisService.__new__(GapAnalysisService)
    service.logger = Mock()
    service._last_dependency_health_check = None
    service._dependency_health_interval = timedelta(minutes=5)

    # Mock dependencies
    service.data_baseline_service = Mock()
    service.universe_resolver = Mock()
    service.catalog_service = Mock()

    # Mock config methods
    service.get_config_value = Mock(return_value={})

    # Initialize required attributes
    service.full_market_lookback_years = 3
    service.fund_data_organization = "trading_day"
    service.fund_data_types = ["margin", "block_trade", "moneyflow"]

    # Initialize estimation params
    service.estimation_params = {
        "stock": {
            "kb_per_trading_day": 50,
            "seconds_per_trading_day": 2,
        },
        "fund_data": {
            "kb_per_trading_day": 200,
            "seconds_per_trading_day": 3,
        },
        "index": {
            "kb_per_trading_day": 30,
            "seconds_per_trading_day": 1,
        },
    }

    # Initialize gate thresholds
    service.gate_thresholds = {
        "max_gaps_warn": 1000,
        "max_gaps_block": 5000,
        "max_time_warn_minutes": 60,
        "max_time_block_minutes": 180,
        "max_volume_warn_mb": 1024,
        "max_volume_block_mb": 5120,
        "max_symbol_gap_days_warn": 365,
        "max_symbol_gap_days_block": 1095,
    }

    return service


def test_baseline_calculation_failure_raises_exception(monkeypatch) -> None:
    """Test that baseline calculation failure raises exception instead of using fallback."""
    service = _make_service_for_tests()

    # Mock baseline service to raise an exception
    service.data_baseline_service.calculate_baseline.side_effect = RuntimeError(
        "baseline service down"
    )

    # Mock other dependencies
    mock_universe_resolver = Mock()
    mock_universe_resolver.get_symbols_by_type.return_value = ["000001.SZ", "000002.SZ"]
    service.universe_resolver = mock_universe_resolver

    mock_catalog_service = Mock()
    # Note: CatalogService coverage methods have been migrated to GapAnalysisService
    service.catalog_service = mock_catalog_service

    # Mock AccurateCoverageAnalyzer for new coverage analysis
    mock_accurate_analyzer = Mock()
    mock_accurate_analyzer.analyze_symbol_coverage.return_value = Mock(
        coverage_ranges=[Mock(start_date="2024-01-01", end_date="2024-01-10")],
        coverage_ratio=0.8,
        total_files=10,
        total_size_bytes=1024000,
        total_records=1000,
    )
    service.accurate_coverage_analyzer = mock_accurate_analyzer

    # Mock _get_actual_data_coverage to avoid further issues
    def mock_get_actual_data_coverage(symbol, data_type, asset_info):
        return {"covered_ranges": [{"start": "2024-01-01", "end": "2024-01-10"}]}

    service._get_actual_data_coverage = mock_get_actual_data_coverage

    # Mock unified_data_type_manager
    mock_unified_data_type_manager = Mock()
    mock_unified_data_type_manager.get_catalog_string.return_value = "stock"
    gap_module.unified_data_type_manager = mock_unified_data_type_manager

    # Test that exception is raised instead of using fallback
    with pytest.raises(BusinessLogicError, match="Baseline data calculation failed"):
        service._analyze_gaps_for_symbols(
            symbols=["000001.SZ", "000002.SZ"],
            data_type=GapDataType.STOCK,
            trace_id="test-trace-id",
        )


def test_target_symbols_resolution_failure_raises_exception(monkeypatch) -> None:
    """Test that target symbols resolution failure raises exception instead of using fallback."""
    service = _make_service_for_tests()

    # Mock universe resolver to raise an exception
    service.universe_resolver.get_symbols_by_type.side_effect = RuntimeError(
        "universe resolver down"
    )

    # Test that exception is raised instead of using fallback
    with pytest.raises(BusinessLogicError, match="Target symbol resolution error"):
        service._resolve_target_symbols(
            symbols=None, data_type=GapDataType.STOCK, use_full_market=True
        )


def test_date_range_calculation_failure_raises_exception(monkeypatch) -> None:
    """日期范围计算失败时，应 fail-fast 抛出异常（避免静默降级生成假结果）。"""
    service = _make_service_for_tests()

    # Mock _ensure_dependency_health to avoid health check issues
    service._ensure_dependency_health = Mock()

    # Mock _convert_to_baseline_data_type to return a valid type
    service._convert_to_baseline_data_type = Mock(return_value="stock")

    # Mock _validate_input_parameters to avoid validation issues
    service._validate_input_parameters = Mock()

    # 直接 mock 实例方法（真实调用点）：_calculate_date_range
    service._calculate_date_range = Mock(side_effect=RuntimeError("time window calculation failed"))

    # 日期范围计算失败属于关键输入缺失：缺口分析无法构造正确时间窗，必须 fail-fast。
    from share.exceptions.core_exceptions import GapAnalysisException

    with pytest.raises(GapAnalysisException, match="time window calculation failed"):
        service.analyze_gaps(
            symbols=["000001.SZ"], data_type=GapDataType.STOCK, trace_id="test-trace-id"
        )
