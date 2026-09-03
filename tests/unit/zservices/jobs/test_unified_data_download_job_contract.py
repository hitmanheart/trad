"""
文件路径：tests/unit/zservices/jobs/test_unified_data_download_job_contract.py
文件名：test_unified_data_download_job_contract.py
文件职责：验证 unified_data_download_job 的外层返回契约，不触发真实下载。
"""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pandas as pd

from zservices.jobs import unified_data_download_job as job


def test_gap_date_range_uses_confirmed_gap_envelope() -> None:
    gaps = [
        SimpleNamespace(
            symbol="000001.SZ",
            start_date="2026-01-05",
            end_date="2026-01-07",
            metadata={"status": "confirmed_gap"},
        ),
        SimpleNamespace(
            symbol="600000.SH",
            start_date="2025-12-01",
            end_date="2025-12-03",
            metadata={"status": "metadata_unavailable"},
        ),
    ]

    confirmed = job._confirmed_gaps(SimpleNamespace(gaps=gaps))
    assert [item.symbol for item in confirmed] == ["000001.SZ"]
    assert job._gap_date_range(confirmed) == (
        datetime(2026, 1, 5),
        datetime(2026, 1, 7),
    )


def test_daily_update_window_is_limited_to_recent_year() -> None:
    start, end = job._compute_recent_3y_date_range(datetime(2026, 9, 3))
    assert (start, end) == ("2025-09-03", "2026-09-03")


def test_load_symbol_universe_uses_injected_stock_pool_factory() -> None:
    stock_pool_manager = Mock()
    stock_pool_manager.get_stock_pool.return_value = pd.DataFrame(
        {"symbol": ["000001.SZ", "600000.SH"]}
    )
    stock_pool_factory = Mock()
    stock_pool_factory.get_stock_pool_manager.return_value = stock_pool_manager
    symbol_service = Mock()
    symbol_service.get_index_symbols.return_value = Mock(symbols=["000001.SH"])

    with (
        patch("trad_data.stock_pool_factory.get_stock_pool_manager_factory") as global_getter,
        patch(
            "zservices.data.unified_symbol_service.get_unified_symbol_service",
            return_value=symbol_service,
        ),
    ):
        stock_symbols, index_symbols = job._load_symbol_universe(
            "unit-trace",
            stock_pool_factory=stock_pool_factory,
        )

    assert stock_symbols == ["000001.SZ", "600000.SH"]
    assert index_symbols == ["000001.SH"]
    stock_pool_factory.get_stock_pool_manager.assert_called_once_with()
    global_getter.assert_not_called()


def test_execute_daily_data_update_returns_no_gap_payload(monkeypatch) -> None:
    monkeypatch.setattr(job.audit_logger, "log", lambda **kwargs: None)
    monkeypatch.setattr(job, "_load_symbol_universe", lambda trace_id: (["000001.SZ"], ["000001.SH"]))
    monkeypatch.setattr(
        job,
        "_run_gap_analysis",
        lambda **kwargs: {
            "success": True,
            "summary": {
                "total_gaps": "0",
                "total_estimated_time_minutes": "0.0",
            },
            "analysis_results": {},
        },
    )

    result = job.execute_daily_data_update(trace_id="unit-test-trace")

    assert result["success"] is True
    analysis = result.get("analysis")
    assert isinstance(analysis, dict)
    summary = analysis.get("summary")
    assert isinstance(summary, dict)
    assert summary.get("total_gaps") == "0"
    assert result["download"] == {"message": "所有数据完整，无需下载"}
    assert isinstance(result["duration_minutes"], float)
    assert isinstance(result["timestamp"], str)
