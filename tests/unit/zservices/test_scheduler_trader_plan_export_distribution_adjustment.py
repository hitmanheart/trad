"""
文件路径：tests/unit/zservices/test_scheduler_trader_plan_export_distribution_adjustment.py
文件名：test_scheduler_trader_plan_export_distribution_adjustment.py
文件职责：
- 验证 TRADER_PLAN_EXPORT 可在显式开关下触发 `distribution_t_track` 盘前修订；
- 验证 formal_active 成功后可按 adopted formal plan 留痕继续刷新 brief / signals；
- 验证该能力默认关闭，不会隐式改变正式主链。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

import pytest

from tests.unit.zservices.trader_plan_export_test_helpers import (
    apply_basic_trader_plan_export_monkeypatches,
    build_trader_plan_export_task,
)
from zservices.accounting.account_snapshot_service import (
    AccountSnapshotService,
    clear_configured_account_snapshot_service_for_tests,
    configure_account_snapshot_service,
)
from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import execute_trader_plan_export
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import TaskPriority

if TYPE_CHECKING:
    from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import _SchedulerLike


@pytest.fixture(autouse=True)
def _configure_account_snapshot_provider() -> object:
    configure_account_snapshot_service(AccountSnapshotService)
    yield
    clear_configured_account_snapshot_service_for_tests()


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


def _scheduler_like(scheduler: _Scheduler) -> _SchedulerLike:
    return cast("_SchedulerLike", scheduler)


def _metadata_dict(task: DataUpdateTask, key: str) -> dict[str, object]:
    value = task.metadata.get(key)
    return value if isinstance(value, dict) else {}


def _object_dict(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _object_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _prepare_common_monkeypatches(monkeypatch) -> None:
    apply_basic_trader_plan_export_monkeypatches(
        monkeypatch,
        summary_csv_path="reports/trader_plans/2026-05-30/summary.csv",
        paper_trading_last_result={"status": "ok"},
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
                "adopted_formal_plan_path": (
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
    task = build_trader_plan_export_task(
        task_id="plan_distribution_adjustment",
        as_of_date="2026-05-30",
        plan_output_root="reports/trader_plans",
        accounting_health_gate_enabled=False,
        priority=TaskPriority.LOW,
        extra_metadata={
            "distribution_t_track_adjustment_enabled": True,
            "distribution_t_track_usage_boundary": "formal_active",
            "distribution_t_track_refresh_trading_plan_brief": True,
            "distribution_t_track_refresh_daily_signals": True,
        },
    )

    ok = execute_trader_plan_export(_scheduler_like(scheduler), task, "trace-distribution-adjustment")

    assert ok is True
    # 账户快照物化后会强制再生成计划；T 轨必须随最终版本再跑一次，
    # 避免最终 final 仍绑定物化前的账户输入。
    assert len(adjustment_calls) == 2
    assert [call["as_of_date"] for call in adjustment_calls] == ["2026-05-30", "2026-05-30"]
    assert [call["usage_boundary"] for call in adjustment_calls] == ["formal_candidate", "formal_candidate"]
    regeneration_meta = _metadata_dict(task, "post_account_materialization_plan_regeneration")
    assert regeneration_meta["status"] == "regenerated"
    refresh_meta = _metadata_dict(task, "distribution_t_track_adjustment_refresh")
    assert refresh_meta["status"] == "ready"
    assert refresh_meta["requested_usage_boundary"] == "formal_active"
    assert refresh_meta["usage_boundary"] == "formal_candidate"
    assert refresh_meta["adjustment_status"] == "final_generated_formal_candidate"
    guard = _object_dict(refresh_meta["boundary_guard"])
    assert guard["formal_active_allowed"] is False
    assert guard["effective_usage_boundary"] == "formal_candidate"
    assert "formal_active_manual_signoff_missing" in _object_list(guard["formal_active_blocking_reasons"])
    assert refresh_meta["refresh_trading_plan_brief"] is True
    assert refresh_meta["refresh_daily_signals"] is True
    assert refresh_meta["adjusted_symbol_count"] == 1
    assert refresh_meta["blocked_symbol_count"] == 1
    assert _object_dict(refresh_meta.get("trading_plan_brief_refresh")).get("status") == "ok"
    assert _object_dict(refresh_meta.get("daily_signals_refresh")).get("ok") is True
    assert len(scheduler.signal_calls) == 2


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

    def _fake_formal_adjustment(**kwargs: Any) -> dict[str, Any]:
        adjustment_calls.append(dict(kwargs))
        return {
            "status": "ready",
            "distribution_plan_adjustment": {
                "adjustment_status": "final_applied_formal",
                "baseline_plan_path": "reports/trader_plans/2026-05-30/trading_plan_baseline.json",
                "final_plan_path": "reports/trader_plans/2026-05-30/trading_plan_final.json",
                "adopted_formal_plan_path": "reports/trader_plans/2026-05-30/trading_plan_final.json",
                "adjusted_symbols": ["002407.SZ"],
                "blocked_symbols": [],
            },
        }

    monkeypatch.setattr(
        "zservices.preflight.distribution_t_track_plan_adjustment_service.generate_distribution_t_track_plan_adjustment",
        _fake_formal_adjustment,
    )
    monkeypatch.setattr(
        "zservices.preflight.trading_plan_briefing_service.generate_trading_plan_briefing_report",
        lambda **kwargs: {"status": "ok", "as_of_date": kwargs.get("as_of_date")},
    )
    _install_trade_gate(monkeypatch)

    scheduler = _Scheduler()
    task = build_trader_plan_export_task(
        task_id="plan_distribution_adjustment_signed",
        as_of_date="2026-05-30",
        plan_output_root="reports/trader_plans",
        accounting_health_gate_enabled=False,
        priority=TaskPriority.LOW,
        extra_metadata={
            "distribution_t_track_adjustment_enabled": True,
            "distribution_t_track_usage_boundary": "formal_active",
            "distribution_t_track_formal_active_manual_signoff_approved": True,
        },
    )

    ok = execute_trader_plan_export(_scheduler_like(scheduler), task, "trace-distribution-adjustment-signed")

    assert ok is True
    assert len(adjustment_calls) == 2
    assert [call["usage_boundary"] for call in adjustment_calls] == ["formal_active", "formal_active"]
    regeneration_meta = _metadata_dict(task, "post_account_materialization_plan_regeneration")
    assert regeneration_meta["status"] == "regenerated"
    refresh_meta = _metadata_dict(task, "distribution_t_track_adjustment_refresh")
    assert refresh_meta["requested_usage_boundary"] == "formal_active"
    assert refresh_meta["usage_boundary"] == "formal_active"
    guard = _object_dict(refresh_meta["boundary_guard"])
    assert guard["formal_active_allowed"] is True
    assert guard["formal_active_blocking_reasons"] == []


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

    def _fake_auto_adjustment(**kwargs: Any) -> dict[str, Any]:
        adjustment_calls.append(dict(kwargs))
        return {
            "status": "ready",
            "distribution_plan_adjustment": {
                "adjustment_status": "final_applied_formal",
                "baseline_plan_path": "reports/trader_plans/2026-05-30/trading_plan_baseline.json",
                "final_plan_path": "reports/trader_plans/2026-05-30/trading_plan_final.json",
                "adopted_formal_plan_path": "reports/trader_plans/2026-05-30/trading_plan_final.json",
                "adjusted_symbols": ["002407.SZ"],
                "blocked_symbols": [],
            },
        }

    monkeypatch.setattr(
        "zservices.preflight.distribution_t_track_plan_adjustment_service.generate_distribution_t_track_plan_adjustment",
        _fake_auto_adjustment,
    )
    monkeypatch.setattr(
        "zservices.preflight.trading_plan_briefing_service.generate_trading_plan_briefing_report",
        lambda **kwargs: {"status": "ok", "as_of_date": kwargs.get("as_of_date")},
    )
    _install_trade_gate(monkeypatch)

    scheduler = _Scheduler()
    task = build_trader_plan_export_task(
        task_id="plan_distribution_adjustment_auto_signed",
        as_of_date="2026-05-30",
        plan_output_root="reports/trader_plans",
        accounting_health_gate_enabled=False,
        priority=TaskPriority.LOW,
        extra_metadata={
            "distribution_t_track_adjustment_enabled": True,
            "distribution_t_track_usage_boundary": "formal_active",
            "distribution_t_track_formal_active_auto_signoff_approved": True,
        },
    )

    ok = execute_trader_plan_export(_scheduler_like(scheduler), task, "trace-distribution-adjustment-auto-signed")

    assert ok is True
    assert len(adjustment_calls) == 2
    assert [call["usage_boundary"] for call in adjustment_calls] == ["formal_active", "formal_active"]
    regeneration_meta = _metadata_dict(task, "post_account_materialization_plan_regeneration")
    assert regeneration_meta["status"] == "regenerated"
    refresh_meta = _metadata_dict(task, "distribution_t_track_adjustment_refresh")
    assert refresh_meta["requested_usage_boundary"] == "formal_active"
    assert refresh_meta["usage_boundary"] == "formal_active"
    guard = _object_dict(refresh_meta["boundary_guard"])
    assert guard["formal_active_allowed"] is True
    assert guard["formal_active_signoff_source"] == "auto"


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

    def _boom(**kwargs: object) -> None:
        _ = kwargs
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
    task = build_trader_plan_export_task(
        task_id="plan_distribution_adjustment_disabled",
        as_of_date="2026-05-30",
        plan_output_root="reports/trader_plans",
        accounting_health_gate_enabled=False,
        priority=TaskPriority.LOW,
    )

    ok = execute_trader_plan_export(_scheduler_like(scheduler), task, "trace-distribution-adjustment-disabled")

    assert ok is True
    assert "distribution_t_track_adjustment_refresh" not in task.metadata
    assert scheduler.signal_calls == []
