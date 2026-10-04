"""
文件路径：tests/unit/zservices/jobs/test_scheduler_trade_gate_offline_compare_task.py
文件名：test_scheduler_trade_gate_offline_compare_task.py
文件职责：验证 scheduler 的 TradeGate 离线对照 handler 的 metadata 数值回退与失败语义。
"""

from __future__ import annotations

import pytest

from zservices.jobs.data_update_scheduler.scheduler_training_mixin import (
    DataUpdateSchedulerTrainingMixin,
)
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


class _Host(DataUpdateSchedulerTrainingMixin):
    pass


def test_scheduler_trade_gate_offline_compare_uses_default_window_days(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trade_gate_offline_compare_service as svc

    def _fake_report(**kwargs: object) -> dict[str, object]:
        assert kwargs["window_mode"] == "calendar_month_last_full"
        assert kwargs["window_days"] == 45
        return {
            "summary": "ok",
            "recommendation": "keep",
            "generated_at": "2026-07-12T12:00:00Z",
            "window_start": "2026-06-01",
            "window_end": "2026-06-30",
        }

    monkeypatch.setattr(svc, "generate_trade_gate_offline_compare_report", _fake_report)
    task = DataUpdateTask(
        task_id="tgoc-default",
        task_type=DataUpdateTaskType.TRADE_GATE_OFFLINE_COMPARE,
        priority=TaskPriority.LOW,
    )

    assert _Host()._execute_trade_gate_offline_compare(task, trace_id="t1") is True
    metadata = task.metadata["trade_gate_offline_compare"]
    assert isinstance(metadata, dict)
    assert metadata["generated"] is True
    assert metadata["window_days"] == 45
    assert metadata["report_status"] == "unknown"
    assert metadata["report_usable"] is False


def test_scheduler_trade_gate_offline_compare_keeps_invalid_window_days_failure() -> None:
    task = DataUpdateTask(
        task_id="tgoc-invalid",
        task_type=DataUpdateTaskType.TRADE_GATE_OFFLINE_COMPARE,
        priority=TaskPriority.LOW,
        metadata={"window_days": "not-a-number"},
    )

    assert _Host()._execute_trade_gate_offline_compare(task, trace_id="t1") is True
    metadata = task.metadata["trade_gate_offline_compare"]
    assert isinstance(metadata, dict)
    assert metadata["generated"] is False
    assert "invalid literal" in str(metadata["error"])


def test_scheduler_trade_gate_offline_compare_exposes_report_error_without_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trade_gate_offline_compare_service as svc

    monkeypatch.setattr(
        svc,
        "generate_trade_gate_offline_compare_report",
        lambda **_: {
            "review_status": "error",
            "summary": "error: unified_backtest_failed: market_data_missing_trading_days",
            "error": {
                "stage": "run_backtest",
                "message": "market_data_missing_trading_days",
            },
            "window_start": "2026-08-01",
            "window_end": "2026-08-31",
        },
    )
    task = DataUpdateTask(
        task_id="tgoc-report-error",
        task_type=DataUpdateTaskType.TRADE_GATE_OFFLINE_COMPARE,
        priority=TaskPriority.LOW,
    )

    assert _Host()._execute_trade_gate_offline_compare(task, trace_id="t1") is True
    metadata = task.metadata["trade_gate_offline_compare"]
    assert isinstance(metadata, dict)
    assert metadata["generated"] is True
    assert metadata["artifact_written"] is True
    assert metadata["report_status"] == "error"
    assert metadata["report_usable"] is False
    assert metadata["error"] == {
        "stage": "run_backtest",
        "message": "market_data_missing_trading_days",
    }
