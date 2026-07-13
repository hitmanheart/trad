# mypy: ignore-errors
#!/usr/bin/env python3
"""Targeted health checks for GapAnalysisService dependencies."""

from datetime import timedelta
from unittest.mock import Mock

import pytest

import zservices.data.gap_analysis_service as gap_module
from share.exceptions.core_exceptions import BusinessLogicError
from zservices.data.gap_analysis_service import GapAnalysisService


def _make_service_for_health_checks() -> GapAnalysisService:
    service = GapAnalysisService.__new__(GapAnalysisService)
    service.logger = Mock()
    service._last_dependency_health_check = None
    service._dependency_health_interval = timedelta(minutes=5)
    return service


def test_dependency_health_failure_reports_and_raises(monkeypatch) -> None:
    service = _make_service_for_health_checks()

    baseline_mock = Mock()
    baseline_mock.check_health.side_effect = RuntimeError("baseline down")
    service.data_baseline_service = baseline_mock

    calendar_mock = Mock()
    calendar_mock.check_health.return_value = None
    monkeypatch.setattr("zservices.data.gap_analysis.mixins.init_config_mixin.get_calendar_service", lambda: calendar_mock)

    audit_log_mock = Mock()
    monkeypatch.setattr(gap_module.audit_logger, "log", audit_log_mock)

    with pytest.raises(BusinessLogicError):
        service._ensure_dependency_health("trace", force_refresh=True)

    audit_log_mock.assert_called_once()
    baseline_mock.check_health.assert_called_once()
    calendar_mock.check_health.assert_not_called()


def test_get_trading_days_detects_calendar_fallback(monkeypatch) -> None:
    service = _make_service_for_health_checks()

    fallback_calendar = Mock()
    fallback_calendar.get_trading_days.return_value = Mock(
        trading_days=[],
        source="workday_fallback",
        cache_hit=False,
        error_message=None,
    )
    # 关键：_get_trading_days 从 init_config_mixin 引用 get_calendar_service
    monkeypatch.setattr(
        "zservices.data.gap_analysis.mixins.init_config_mixin.get_calendar_service",
        lambda: fallback_calendar,
    )

    audit_log_mock = Mock()
    monkeypatch.setattr(gap_module.audit_logger, "log", audit_log_mock)

    with pytest.raises(BusinessLogicError):
        service._get_trading_days("2024-01-01", "2024-01-07")

    audit_log_mock.assert_called_once()
    fallback_calendar.get_trading_days.assert_called_once()
