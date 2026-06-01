"""
文件路径：tests/unit/zservices/test_scheduler_trader_plan_export_distribution_adjustment.py
文件名：test_scheduler_trader_plan_export_distribution_adjustment.py
文件职责：
- 验证 TRADER_PLAN_EXPORT 可在显式开关下触发 `distribution_t_track` 盘前修订；
- 验证 formal_active 成功后可按既有 default 入口继续刷新 brief / signals；
- 验证该能力默认关闭，不会隐式改变正式主链。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import execute_trader_plan_export
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


class _Scheduler:
    def __init__(self) -> None:
        self.logger = logging.getLogger("test_scheduler_trader_plan_export_distribution_adjustment")
        self.completed_tasks: dict[str, object] = {}
        self.config = SimpleNamespace(history_dir="runtime_data/history")
        self.signal_calls: list[dict[str, Any]] = []

    def _execute_signal_generation(self, task: DataUpdateTask, trace_id: str) -> bool:
        self.signal_calls.append(
            {
                "task_id": task.task_id,
                "trace_id": trace_id,
                "as_of_date": str(task.metadata.get("as_of_date") or ""),
                "plan_output_root": str(task.metadata.get("plan_output_root") or ""),
            }
        )
        task.metadata["signal_generation"] = {
            "status": "ok",
            "reason": "",
            "output_path": str(task.metadata.get("output_path") or ""),
        }
        return True


def _prepare_common_monkeypatches(monkeypatch) -> None:
    monkeypatch.setattr(
        "zservices.preflight.local_data_coverage_service.ensure_local_stock_daily_covers_trading_day_window",
        lambda **kwargs: {"status": "ok", "excluded_symbols": []},
    )
    monkeypatch.setattr(
        "zservices.accounting.account_snapshot_service.AccountSnapshotService.try_build_account_config",
        lambda self, as_of_date: {"source": "test", "equity": 100000.0},
    )
    monkeypatch.setattr(
        "zservices.preflight.paper_trading_feedback_service.generate_paper_trading_feedback_report",
        lambda **kwargs: {"status": "ok"},
    )
    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service.generate_paper_trading_last_report",
        lambda **kwargs: {"status": "ok"},
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._persist_trader_plan_summary_snapshot",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._write_summary_csv",
        lambda **kwargs: "reports/trader_plans/2026-05-30/summary.csv",
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._refresh_held_action_score_shadow_after_plan_export",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._refresh_held_action_formal_candidate_evidence_after_plan_export",
        lambda *args, **kwargs: None,
    )


def _write_formal_pre_review_ready(root: Path) -> None:
    path = root / "runtime_data" / "research" / "distribution_t_track" / "distribution_t_track_formal_pre_review_last.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "status": "ready",
                "review_summary": {
                    "review_status": "ready_for_manual_formal_candidate_review",
                    "recommended_usage_boundary": "formal_candidate",
                    "formal_candidate_ready": True,
                    "formal_active_ready": False,
                    "manual_signoff_required": True,
                },
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )


def _install_trade_gate(monkeypatch) -> None:
    class _TradeGateService:
        def __init__(self, gate_version_id: str) -> None:
            self.gate_version_id = gate_version_id

        def decide(self, **kwargs) -> dict[str, Any]:
            return {"status": "ok", "trade_enabled": True, "reason": "test"}

    monkeypatch.setattr("zservices.trading.trade_gate_service.TradeGateService", _TradeGateService)


def test_execute_trader_plan_export_downgrades_formal_active_without_manual_signoff(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _prepare_common_monkeypatches(monkeypatch)

    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-05-30"
    plan_dir.mkdir(parents=True, exist_ok=True)
    plan_path = plan_dir / "trading_plan_default.json"
    plan_path.write_text(
        json.dumps(
            {
                "plan_metadata": {"trader_type": "default", "as_of_date": "2026-05-30"},
                "trading_plan": {
                    "status": "ok",
                    "orders": [
                        {
                            "symbol": "002407.SZ",
                            "action": "buy",
                            "quantity": 100,
                            "price": 20.0,
                            "value": 2000.0,
                        }
                    ],
                },
                "signals": [],
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._collect_plan_files",
        lambda **kwargs: [str(plan_path)],
    )

    adjustment_calls: list[dict[str, Any]] = []
    def _fake_adjustment(**kwargs):
        adjustment_calls.append(dict(kwargs))
        usage_boundary = str(kwargs.get("usage_boundary") or "")
        return {
            "status": "ready",
            "distribution_plan_adjustment": {
                "adjustment_status": (
                    "final_applied_formal"
                    if usage_boundary == "formal_active"
                    else "final_generated_formal_candidate"
                ),
                "baseline_plan_path": "reports/trader_plans/2026-05-30/trading_plan_baseline.json",
                "final_plan_path": "reports/trader_plans/2026-05-30/trading_plan_final.json",
                "default_plan_path_after_apply": (
                    "reports/trader_plans/2026-05-30/trading_plan_final.json"
                    if usage_boundary == "formal_active"
                    else "reports/trader_plans/2026-05-30/trading_plan_baseline.json"
                ),
                "adjusted_symbols": ["002407.SZ"],
                "blocked_symbols": ["688347.SH"],
            },
        }

    monkeypatch.setattr(
        "zservices.preflight.distribution_t_track_plan_adjustment_service.generate_distribution_t_track_plan_adjustment",
        _fake_adjustment,
    )
    monkeypatch.setattr(
        "zservices.preflight.trading_plan_briefing_service.generate_trading_plan_briefing_report",
        lambda **kwargs: {"status": "ok", "as_of_date": kwargs.get("as_of_date")},
    )

    _install_trade_gate(monkeypatch)

    scheduler = _Scheduler()
    task = DataUpdateTask(
        task_id="plan_distribution_adjustment",
        task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
        priority=TaskPriority.LOW,
        metadata={
            "as_of_date": "2026-05-30",
            "plan_output_root": "reports/trader_plans",
            "distribution_t_track_adjustment_enabled": True,
            "distribution_t_track_usage_boundary": "formal_active",
            "distribution_t_track_refresh_trading_plan_brief": True,
            "distribution_t_track_refresh_daily_signals": True,
        },
    )

    ok = execute_trader_plan_export(scheduler, task, "trace-distribution-adjustment")

    assert ok is True
    assert len(adjustment_calls) == 1
    call = adjustment_calls[0]
    assert call["as_of_date"] == "2026-05-30"
    assert call["usage_boundary"] == "formal_candidate"
    refresh_meta = task.metadata.get("distribution_t_track_adjustment_refresh") or {}
    assert refresh_meta["status"] == "ready"
    assert refresh_meta["requested_usage_boundary"] == "formal_active"
    assert refresh_meta["usage_boundary"] == "formal_candidate"
    assert refresh_meta["adjustment_status"] == "final_generated_formal_candidate"
    guard = refresh_meta["boundary_guard"]
    assert guard["formal_active_allowed"] is False
    assert guard["effective_usage_boundary"] == "formal_candidate"
    assert "formal_active_manual_signoff_missing" in guard["formal_active_blocking_reasons"]
    assert refresh_meta["refresh_trading_plan_brief"] is True
    assert refresh_meta["refresh_daily_signals"] is True
    assert refresh_meta["adjusted_symbol_count"] == 1
    assert refresh_meta["blocked_symbol_count"] == 1
    assert (refresh_meta.get("trading_plan_brief_refresh") or {}).get("status") == "ok"
    assert (refresh_meta.get("daily_signals_refresh") or {}).get("ok") is True
    assert len(scheduler.signal_calls) == 1


def test_execute_trader_plan_export_allows_formal_active_with_pre_review_and_manual_signoff(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _prepare_common_monkeypatches(monkeypatch)
    _write_formal_pre_review_ready(tmp_path)

    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-05-30"
    plan_dir.mkdir(parents=True, exist_ok=True)
    plan_path = plan_dir / "trading_plan_default.json"
    plan_path.write_text(
        json.dumps(
            {
                "plan_metadata": {"trader_type": "default", "as_of_date": "2026-05-30"},
                "trading_plan": {"status": "ok", "orders": []},
                "signals": [],
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._collect_plan_files",
        lambda **kwargs: [str(plan_path)],
    )

    adjustment_calls: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "zservices.preflight.distribution_t_track_plan_adjustment_service.generate_distribution_t_track_plan_adjustment",
        lambda **kwargs: adjustment_calls.append(dict(kwargs))
        or {
            "status": "ready",
            "distribution_plan_adjustment": {
                "adjustment_status": "final_applied_formal",
                "baseline_plan_path": "reports/trader_plans/2026-05-30/trading_plan_baseline.json",
                "final_plan_path": "reports/trader_plans/2026-05-30/trading_plan_final.json",
                "default_plan_path_after_apply": "reports/trader_plans/2026-05-30/trading_plan_final.json",
                "adjusted_symbols": ["002407.SZ"],
                "blocked_symbols": [],
            },
        },
    )
    monkeypatch.setattr(
        "zservices.preflight.trading_plan_briefing_service.generate_trading_plan_briefing_report",
        lambda **kwargs: {"status": "ok", "as_of_date": kwargs.get("as_of_date")},
    )
    _install_trade_gate(monkeypatch)

    scheduler = _Scheduler()
    task = DataUpdateTask(
        task_id="plan_distribution_adjustment_signed",
        task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
        priority=TaskPriority.LOW,
        metadata={
            "as_of_date": "2026-05-30",
            "plan_output_root": "reports/trader_plans",
            "distribution_t_track_adjustment_enabled": True,
            "distribution_t_track_usage_boundary": "formal_active",
            "distribution_t_track_formal_active_manual_signoff_approved": True,
        },
    )

    ok = execute_trader_plan_export(scheduler, task, "trace-distribution-adjustment-signed")

    assert ok is True
    assert len(adjustment_calls) == 1
    assert adjustment_calls[0]["usage_boundary"] == "formal_active"
    refresh_meta = task.metadata.get("distribution_t_track_adjustment_refresh") or {}
    assert refresh_meta["requested_usage_boundary"] == "formal_active"
    assert refresh_meta["usage_boundary"] == "formal_active"
    assert refresh_meta["boundary_guard"]["formal_active_allowed"] is True
    assert refresh_meta["boundary_guard"]["formal_active_blocking_reasons"] == []


def test_execute_trader_plan_export_allows_formal_active_with_pre_review_and_auto_signoff(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _prepare_common_monkeypatches(monkeypatch)
    _write_formal_pre_review_ready(tmp_path)

    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-05-30"
    plan_dir.mkdir(parents=True, exist_ok=True)
    plan_path = plan_dir / "trading_plan_default.json"
    plan_path.write_text(
        json.dumps(
            {
                "plan_metadata": {"trader_type": "default", "as_of_date": "2026-05-30"},
                "trading_plan": {"status": "ok", "orders": []},
                "signals": [],
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._collect_plan_files",
        lambda **kwargs: [str(plan_path)],
    )

    adjustment_calls: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "zservices.preflight.distribution_t_track_plan_adjustment_service.generate_distribution_t_track_plan_adjustment",
        lambda **kwargs: adjustment_calls.append(dict(kwargs))
        or {
            "status": "ready",
            "distribution_plan_adjustment": {
                "adjustment_status": "final_applied_formal",
                "baseline_plan_path": "reports/trader_plans/2026-05-30/trading_plan_baseline.json",
                "final_plan_path": "reports/trader_plans/2026-05-30/trading_plan_final.json",
                "default_plan_path_after_apply": "reports/trader_plans/2026-05-30/trading_plan_final.json",
                "adjusted_symbols": ["002407.SZ"],
                "blocked_symbols": [],
            },
        },
    )
    monkeypatch.setattr(
        "zservices.preflight.trading_plan_briefing_service.generate_trading_plan_briefing_report",
        lambda **kwargs: {"status": "ok", "as_of_date": kwargs.get("as_of_date")},
    )
    _install_trade_gate(monkeypatch)

    scheduler = _Scheduler()
    task = DataUpdateTask(
        task_id="plan_distribution_adjustment_auto_signed",
        task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
        priority=TaskPriority.LOW,
        metadata={
            "as_of_date": "2026-05-30",
            "plan_output_root": "reports/trader_plans",
            "distribution_t_track_adjustment_enabled": True,
            "distribution_t_track_usage_boundary": "formal_active",
            "distribution_t_track_formal_active_auto_signoff_approved": True,
        },
    )

    ok = execute_trader_plan_export(scheduler, task, "trace-distribution-adjustment-auto-signed")

    assert ok is True
    assert len(adjustment_calls) == 1
    assert adjustment_calls[0]["usage_boundary"] == "formal_active"
    refresh_meta = task.metadata.get("distribution_t_track_adjustment_refresh") or {}
    assert refresh_meta["requested_usage_boundary"] == "formal_active"
    assert refresh_meta["usage_boundary"] == "formal_active"
    assert refresh_meta["boundary_guard"]["formal_active_allowed"] is True
    assert refresh_meta["boundary_guard"]["formal_active_signoff_source"] == "auto"


def test_execute_trader_plan_export_skips_distribution_t_track_adjustment_by_default(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _prepare_common_monkeypatches(monkeypatch)

    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-05-30"
    plan_dir.mkdir(parents=True, exist_ok=True)
    plan_path = plan_dir / "trading_plan_default.json"
    plan_path.write_text(
        json.dumps(
            {
                "plan_metadata": {"trader_type": "default", "as_of_date": "2026-05-30"},
                "trading_plan": {"status": "ok", "orders": []},
                "signals": [],
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._collect_plan_files",
        lambda **kwargs: [str(plan_path)],
    )

    def _boom(**kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("distribution_t_track adjustment should stay disabled by default")

    monkeypatch.setattr(
        "zservices.preflight.distribution_t_track_plan_adjustment_service.generate_distribution_t_track_plan_adjustment",
        _boom,
    )

    class _TradeGateService:
        def __init__(self, gate_version_id: str) -> None:
            self.gate_version_id = gate_version_id

        def decide(self, **kwargs) -> dict[str, Any]:
            return {"status": "ok", "trade_enabled": True, "reason": "test"}

    monkeypatch.setattr("zservices.trading.trade_gate_service.TradeGateService", _TradeGateService)

    scheduler = _Scheduler()
    task = DataUpdateTask(
        task_id="plan_distribution_adjustment_disabled",
        task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
        priority=TaskPriority.LOW,
        metadata={"as_of_date": "2026-05-30", "plan_output_root": "reports/trader_plans"},
    )

    ok = execute_trader_plan_export(scheduler, task, "trace-distribution-adjustment-disabled")

    assert ok is True
    assert "distribution_t_track_adjustment_refresh" not in task.metadata
    assert scheduler.signal_calls == []
