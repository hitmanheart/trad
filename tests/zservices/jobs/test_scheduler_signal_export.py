"""
文件路径：tests/zservices/jobs/test_scheduler_signal_export.py
文件名：test_scheduler_signal_export.py
主要职责：验证 daily_workflow 的 SIGNAL_GENERATION 只做“基于已落盘计划的信号导出”，不再由 UI/选股结果自造交易语义。
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from zservices.jobs.data_update_scheduler.scheduler_selection_mixin import (
    DataUpdateSchedulerSelectionMixin,
)
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


class _Scheduler(DataUpdateSchedulerSelectionMixin):
    def __init__(self) -> None:
        self.completed_tasks: dict[str, object] = {}

    def _json_safe(self, payload):  # noqa: ANN001
        return payload

    def _write_json(self, path: Path, payload) -> None:  # noqa: ANN001
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _write_plan(path: Path, *, trader_type: str, as_of_date: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "plan_metadata": {"as_of_date": as_of_date, "trader_type": trader_type},
                "trading_plan": {"orders": [], "status": "ok"},
                "signals": [
                    {
                        "symbol": "000001.SZ",
                        "target_position": 0.2,
                        "signal_strength": 0.7,
                        "confidence": 0.9,
                        "source_traders": [trader_type],
                        "owner_trader": trader_type,
                        "seat_id": trader_type,
                        "supporting_traders": [],
                    }
                ],
                "diagnostics": {"test": True},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def test_signal_generation_exports_from_trader_plans(tmp_path: Path) -> None:
    as_of_date = "2026-01-07"
    plan_root = tmp_path / "reports" / "trader_plans"
    plan_dir = plan_root / as_of_date
    out_dir = tmp_path / "runtime_data" / "daily_signals"

    _write_plan(plan_dir / "trading_plan_default.json", trader_type="default", as_of_date=as_of_date)
    _write_plan(plan_dir / "trading_plan_stable.json", trader_type="stable", as_of_date=as_of_date)

    scheduler = _Scheduler()
    task = DataUpdateTask(
        task_id="wf1_signal",
        task_type=DataUpdateTaskType.SIGNAL_GENERATION,
        priority=TaskPriority.NORMAL,
        metadata={
            "workflow_id": "wf1",
            "as_of_date": as_of_date,
            "plan_output_root": str(plan_root),
            "output_path": str(out_dir),
            "primary_trader_type": "stable",
        },
    )

    with patch("zservices.trading.trade_gate_service.TradeGateService") as mock_gate:
        mock_gate.return_value.decide.return_value = {"status": "ok", "test": True}
        ok = scheduler._execute_signal_generation(task, trace_id="t1")

    assert ok is True
    meta = task.metadata.get("signal_generation") or {}
    assert meta.get("generated") is True

    signals_csv = Path(str(meta["output_path"]))
    content = signals_csv.read_text(encoding="utf-8")
    assert "000001.SZ" in content
    assert "owner_trader" in content
    assert "seat_id" in content
    import pandas as pd
    df = pd.read_csv(signals_csv)
    assert set(df.columns) >= {"symbol", "position_size", "signal_strength", "confidence", "analysis_date", "source_traders", "owner_trader", "seat_id", "supporting_traders"}

    by_trader = meta.get("signal_generation_by_trader") or {}
    assert "stable" in by_trader
    stable_csv = Path(str(by_trader["stable"]["output_path"]))
    assert stable_csv.exists()

    gate_meta = task.metadata.get("trade_gate_post_signal") or {}
    assert gate_meta.get("generated") in {True, False}  # 防御性：失败不阻断信号导出


def test_signal_generation_fails_fast_when_plan_missing(tmp_path: Path) -> None:
    as_of_date = "2026-01-07"
    plan_root = tmp_path / "reports" / "trader_plans"
    out_dir = tmp_path / "runtime_data" / "daily_signals"

    scheduler = _Scheduler()
    task = DataUpdateTask(
        task_id="wf1_signal",
        task_type=DataUpdateTaskType.SIGNAL_GENERATION,
        priority=TaskPriority.NORMAL,
        metadata={
            "workflow_id": "wf1",
            "as_of_date": as_of_date,
            "plan_output_root": str(plan_root),
            "output_path": str(out_dir),
        },
    )

    ok = scheduler._execute_signal_generation(task, trace_id="t1")
    assert ok is False
    assert task.error_message == "missing_trading_plan_default"
    meta = task.metadata.get("signal_generation") or {}
    assert meta.get("generated") is False
    assert meta.get("reason") == "missing_trading_plan_default"
