"""
文件路径：tests/zservices/jobs/test_scheduler_signal_export.py
文件名：test_scheduler_signal_export.py
主要职责：验证 daily_workflow 的 SIGNAL_GENERATION 只做"基于已落盘计划的信号导出"，不再由 UI/选股结果自造交易语义。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from unittest.mock import patch

from zservices.jobs.data_update_scheduler.context_utils import CompletedTaskLike
from zservices.jobs.data_update_scheduler.scheduler_selection_mixin import (
    DataUpdateSchedulerSelectionMixin,
)
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority
from zservices.preflight.distribution_t_track_plan_adjustment_service import (
    generate_distribution_t_track_plan_adjustment,
)


class _Scheduler(DataUpdateSchedulerSelectionMixin):
    def __init__(self) -> None:
        self.completed_tasks: dict[str, CompletedTaskLike] = {}

    def _json_safe(self, payload: object) -> object:
        return payload

    def _write_json(self, path: Path, payload: object) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _mapping_or_empty(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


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


def _write_distribution_calendar(repo_root: Path) -> None:
    path = repo_root / "trad_data" / "unified" / "trading_calendar.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("cal_date,is_open\n20260529,1\n20260530,1\n", encoding="utf-8")


def _write_distribution_dragon_tiger(repo_root: Path) -> None:
    path = repo_root / "trad_data" / "unified" / "raw" / "dragon_tiger" / "20260529_dragon_tiger.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        (
            "trade_date,ts_code,name,close,pct_change,turnover_rate,amount,l_sell,l_buy,l_amount,"
            "net_amount,net_rate,amount_rate,float_values,reason\n"
            "2026-05-29,002407.SZ,多氟多,20.0,1.0,2.0,1000000,800000,100000,900000,700000,0.7,0.9,3000000,net_sell\n"
        ),
        encoding="utf-8",
    )


def _write_distribution_fact(runtime_root: Path) -> None:
    path = runtime_root / "distribution_risk_fact_last.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "status": "ready",
                "as_of_date": "2026-05-29",
                "fact_map": {
                    "688347.SH": {
                        "schema_version": "distribution_risk_fact_v1",
                        "as_of_date": "2026-05-29",
                        "ts_code": "688347.SH",
                        "risk_score": 78.0,
                        "risk_level": "high",
                        "confidence_score": 0.8,
                        "confidence_level": "high",
                        "source_dates": {"structure_trade_date": "2026-05-29", "fact_generated_at": "2026-05-30T00:30:00Z"},
                        "usage_boundary": "research_only",
                    },
                    "002407.SZ": {
                        "schema_version": "distribution_risk_fact_v1",
                        "as_of_date": "2026-05-29",
                        "ts_code": "002407.SZ",
                        "risk_score": 92.0,
                        "risk_level": "critical",
                        "confidence_score": 0.9,
                        "confidence_level": "high",
                        "source_dates": {"structure_trade_date": "2026-05-29", "fact_generated_at": "2026-05-30T00:30:00Z"},
                        "usage_boundary": "research_only",
                    },
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def _write_distribution_default_plan(plan_dir: Path) -> None:
    _write_plan(plan_dir / "trading_plan_final.json", trader_type="default", as_of_date="2026-05-30")
    plan_payload = json.loads((plan_dir / "trading_plan_final.json").read_text(encoding="utf-8"))
    plan_payload["plan_metadata"]["generated_at"] = "2026-05-29T17:30:00+08:00"
    plan_payload["trading_plan"]["orders"] = [
        {
            "symbol": "002407.SZ",
            "action": "buy",
            "action_type": "buy",
            "quantity": 100,
            "price": 20.0,
            "value": 2000.0,
            "owner_trader": "trend",
            "seat_id": "trend",
            "policy_scope": "seat",
        },
        {
            "symbol": "300001.SZ",
            "action": "buy",
            "action_type": "buy",
            "quantity": 100,
            "price": 10.0,
            "value": 1000.0,
            "owner_trader": "stable",
            "seat_id": "stable",
            "policy_scope": "seat",
        },
    ]
    plan_payload["signals"] = [
        {
            "symbol": "688347.SH",
            "target_position": 0.5,
            "current_position": 0.5,
            "delta_target_position": 0.0,
            "local_intended_target_position_before_position_sizing": 0.5,
            "reasoning": "baseline held",
            "has_position": True,
            "owner_trader": "trend",
            "seat_id": "trend",
            "seat_action_mode": "held_keep",
            "current_symbol_position": {
                "symbol": "688347.SH",
                "owner_trader": "trend",
                "seat_id": "trend",
                "shares_total": 100.0,
                "sellable_shares": 100.0,
                "avg_cost": 50.0,
                "has_position": True,
            },
        },
        {
            "symbol": "002407.SZ",
            "target_position": 0.3,
            "current_position": 0.0,
            "delta_target_position": 0.3,
            "local_intended_target_position_before_position_sizing": 0.3,
            "reasoning": "baseline candidate",
            "has_position": False,
            "owner_trader": "trend",
            "seat_id": "trend",
            "seat_action_mode": "active_buy",
        },
        {
            "symbol": "300001.SZ",
            "target_position": 0.2,
            "current_position": 0.0,
            "delta_target_position": 0.2,
            "local_intended_target_position_before_position_sizing": 0.2,
            "reasoning": "baseline candidate 2",
            "has_position": False,
            "owner_trader": "stable",
            "seat_id": "stable",
            "seat_action_mode": "active_buy",
        },
    ]
    (plan_dir / "trading_plan_final.json").write_text(json.dumps(plan_payload, ensure_ascii=False), encoding="utf-8")


def test_signal_generation_exports_from_trader_plans(tmp_path: Path) -> None:
    as_of_date = "2026-01-07"
    plan_root = tmp_path / "reports" / "trader_plans"
    plan_dir = plan_root / as_of_date
    out_dir = tmp_path / "runtime_data" / "daily_signals"

    _write_plan(plan_dir / "trading_plan_final.json", trader_type="default", as_of_date=as_of_date)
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
    meta = _mapping_or_empty(task.metadata.get("signal_generation"))
    assert meta.get("generated") is True

    signals_csv = Path(str(meta["output_path"]))
    content = signals_csv.read_text(encoding="utf-8")
    assert "000001.SZ" in content
    assert "owner_trader" in content
    assert "seat_id" in content
    import pandas as pd
    df = pd.read_csv(signals_csv)
    assert set(df.columns) >= {"symbol", "position_size", "signal_strength", "confidence", "analysis_date", "source_traders", "owner_trader", "seat_id", "supporting_traders"}

    by_trader = _mapping_or_empty(meta.get("signal_generation_by_trader"))
    assert "stable" in by_trader
    stable_signal_export = _mapping_or_empty(by_trader.get("stable"))
    stable_csv = Path(str(stable_signal_export.get("output_path") or ""))
    assert stable_csv.exists()

    gate_meta = _mapping_or_empty(task.metadata.get("trade_gate_post_signal"))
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
    assert task.error_message == "missing_formal_team_plan"
    meta = _mapping_or_empty(task.metadata.get("signal_generation"))
    assert meta.get("generated") is False
    assert meta.get("reason") == "missing_formal_team_plan"


def test_signal_generation_fails_fast_when_only_baseline_exists(tmp_path: Path) -> None:
    as_of_date = "2026-01-07"
    plan_root = tmp_path / "reports" / "trader_plans"
    out_dir = tmp_path / "runtime_data" / "daily_signals"
    baseline_dir = plan_root / as_of_date
    baseline_dir.mkdir(parents=True, exist_ok=True)
    (baseline_dir / "trading_plan_baseline.json").write_text("{}", encoding="utf-8")

    scheduler = _Scheduler()
    task = DataUpdateTask(
        task_id="wf1_signal_baseline_only",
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
    assert task.error_message == "missing_formal_team_plan"
    meta = _mapping_or_empty(task.metadata.get("signal_generation"))
    assert meta.get("generated") is False
    assert meta.get("reason") == "missing_formal_team_plan"


def test_signal_generation_reads_formal_active_default_after_t_track_adjustment(tmp_path: Path) -> None:
    as_of_date = "2026-05-30"
    runtime_root = tmp_path / "runtime_data"
    plan_root = tmp_path / "reports" / "trader_plans"
    plan_dir = plan_root / as_of_date
    out_dir = tmp_path / "runtime_data" / "daily_signals"

    _write_distribution_calendar(tmp_path)
    _write_distribution_dragon_tiger(tmp_path)
    _write_distribution_fact(runtime_root)
    _write_distribution_default_plan(plan_dir)

    adjusted = generate_distribution_t_track_plan_adjustment(
        as_of_date=as_of_date,
        runtime_root=runtime_root,
        plan_root=plan_root,
        repo_root=tmp_path,
        usage_boundary="formal_active",
        write=True,
    )
    adjustment = _mapping_or_empty(adjusted.get("distribution_plan_adjustment"))
    assert adjustment.get("adjustment_status") == "final_applied_formal"

    scheduler = _Scheduler()
    task = DataUpdateTask(
        task_id="wf1_signal_adjusted",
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
        ok = scheduler._execute_signal_generation(task, trace_id="t2")

    assert ok is True
    import pandas as pd

    signal_generation = _mapping_or_empty(task.metadata.get("signal_generation"))
    signals_csv = Path(str(signal_generation.get("output_path") or ""))
    df = pd.read_csv(signals_csv)
    keyed = {str(row["symbol"]): float(row["position_size"]) for _, row in df.iterrows()}
    assert keyed["688347.SH"] == 0.425
    assert keyed["002407.SZ"] == 0.0
    assert keyed["300001.SZ"] == 0.2
