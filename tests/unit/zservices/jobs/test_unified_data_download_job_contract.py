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
import pytest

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
            "analysis_results": {
                "stock": SimpleNamespace(gaps=[], total_gaps=0, total_symbols=1),
            },
        },
    )
    status_updates: list[dict[str, object]] = []
    monkeypatch.setattr(
        job,
        "_update_mongodb_task_status",
        lambda task_id, **kwargs: status_updates.append({"task_id": task_id, **kwargs}),
    )

    result = job.execute_daily_data_update(
        trace_id="unit-test-trace",
        mongodb_task_id="mongo-task-no-gap",
    )

    assert result["success"] is True
    analysis = result.get("analysis")
    assert isinstance(analysis, dict)
    summary = analysis.get("summary")
    assert isinstance(summary, dict)
    assert summary.get("total_gaps") == "0"
    assert result["download"] == {"message": "所有数据完整，无需下载"}
    assert isinstance(result["duration_minutes"], float)
    assert isinstance(result["timestamp"], str)
    assert status_updates == [
        {
            "task_id": "mongo-task-no-gap",
            "status": "completed",
            "progress": 100,
            "current_step": "无缺口，无需下载",
        }
    ]


def test_execute_daily_data_update_closes_mongodb_task_when_analysis_fails(monkeypatch) -> None:
    monkeypatch.setattr(job.audit_logger, "log", lambda **kwargs: None)
    monkeypatch.setattr(job, "_load_symbol_universe", lambda trace_id: (["000001.SZ"], ["000001.SH"]))
    monkeypatch.setattr(
        job,
        "_run_gap_analysis",
        lambda **kwargs: {"success": False, "error": "gap service unavailable"},
    )
    status_updates: list[dict[str, object]] = []
    monkeypatch.setattr(
        job,
        "_update_mongodb_task_status",
        lambda task_id, **kwargs: status_updates.append({"task_id": task_id, **kwargs}),
    )

    result = job.execute_daily_data_update(
        trace_id="unit-test-analysis-error",
        mongodb_task_id="mongo-task-analysis-error",
    )

    assert result["success"] is False
    assert result["stage"] == "analysis"
    assert status_updates == [
        {
            "task_id": "mongo-task-analysis-error",
            "status": "failed",
            "progress": 0,
            "error": "gap_analysis_failed: gap service unavailable",
        }
    ]


@pytest.mark.parametrize("total_gaps", [0, 1])
def test_execute_daily_data_update_marks_analysis_failure_as_incomplete(
    monkeypatch: pytest.MonkeyPatch, total_gaps: int
) -> None:
    """缺口分析未能给出可执行结果时，不能伪装成成功下载。"""
    analysis_results: dict[str, object] = {
        "stock": {"error": "provider unavailable", "success": False, "total_gaps": 0},
    }
    incomplete_types = ["stock"]
    if total_gaps:
        analysis_results["index"] = SimpleNamespace(
            gaps=[SimpleNamespace(metadata={"status": "metadata_unavailable"})],
            total_gaps=1,
            total_symbols=1,
        )
        incomplete_types = ["index", "stock"]
    monkeypatch.setattr(job.audit_logger, "log", lambda **kwargs: None)
    monkeypatch.setattr(job, "_load_symbol_universe", lambda trace_id: (["000001.SZ"], ["000001.SH"]))
    monkeypatch.setattr(
        job,
        "_run_gap_analysis",
        lambda **kwargs: {
            "success": True,
            "summary": {"total_gaps": total_gaps, "total_estimated_time_minutes": 0.0},
            "analysis_results": analysis_results,
        },
    )
    download_core = Mock(side_effect=AssertionError("no confirmed gaps to download"))
    monkeypatch.setattr(
        "zservices.data.core.unified_download_core.UnifiedDataDownloadCore", download_core
    )
    status_updates: list[dict[str, object]] = []
    monkeypatch.setattr(
        job,
        "_update_mongodb_task_status",
        lambda task_id, **kwargs: status_updates.append({"task_id": task_id, **kwargs}),
    )

    result = job.execute_daily_data_update(
        trace_id="unit-test-analysis-failure",
        mongodb_task_id="mongo-task-1",
    )

    assert result["success"] is False
    download = result.get("download")
    assert isinstance(download, dict)
    summary = download.get("summary")
    assert isinstance(summary, dict)
    assert summary.get("total_failed") == len(incomplete_types)
    assert summary.get("incomplete_types") == incomplete_types
    details = download.get("details")
    assert isinstance(details, dict)
    assert details.get("stock") == {
        "success": False,
        "skipped": True,
        "reason": "analysis_failed",
        "error": "provider unavailable",
    }
    assert status_updates[-1]["status"] == "failed"
    assert f"failed_items={len(incomplete_types)}" in str(status_updates[-1]["error"])
    assert f"incomplete_types={','.join(incomplete_types)}" in str(status_updates[-1]["error"])
    download_core.assert_not_called()


def test_execute_daily_data_update_detects_failed_result_without_failed_symbols(monkeypatch) -> None:
    """底层失败即使未列出失败标的，也必须让整批任务失败。"""
    import zservices.data.core.unified_download_core as core_module

    gap = SimpleNamespace(
        symbol="000001.SZ",
        start_date="2026-09-01",
        end_date="2026-09-01",
        metadata={"status": "confirmed_gap"},
    )
    gap_result = SimpleNamespace(
        gaps=[gap],
        total_gaps=1,
        total_symbols=1,
    )

    class _FailedCore:
        def __init__(self, **kwargs: object) -> None:
            _ = kwargs

        def initialize(self) -> None:
            return None

        def download_data(self, **kwargs: object) -> SimpleNamespace:
            _ = kwargs
            return SimpleNamespace(
                status=SimpleNamespace(value="failed"),
                completed_symbols=0,
                failed_symbols=[],
                duration_seconds=0.1,
            )

    monkeypatch.setattr(job.audit_logger, "log", lambda **kwargs: None)
    monkeypatch.setattr(job, "_load_symbol_universe", lambda trace_id: (["000001.SZ"], ["000001.SH"]))
    monkeypatch.setattr(
        job,
        "_run_gap_analysis",
        lambda **kwargs: {
            "success": True,
            "summary": {"total_gaps": 1, "total_estimated_time_minutes": 1.0},
            "analysis_results": {"stock": gap_result},
        },
    )
    monkeypatch.setattr(core_module, "UnifiedDataDownloadCore", _FailedCore)
    monkeypatch.setattr(
        "zservices.data.gap_analysis_service.get_gap_analysis_service",
        lambda: object(),
    )

    result = job.execute_daily_data_update(trace_id="unit-test-empty-failed-symbols")

    assert result["success"] is False
    download = result.get("download")
    assert isinstance(download, dict)
    summary = download.get("summary")
    assert isinstance(summary, dict)
    assert summary.get("total_failed") == 0
    assert summary.get("incomplete_types") == ["stock"]
