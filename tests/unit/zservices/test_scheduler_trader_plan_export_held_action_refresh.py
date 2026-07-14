"""
文件路径：tests/unit/zservices/test_scheduler_trader_plan_export_held_action_refresh.py
文件名：test_scheduler_trader_plan_export_held_action_refresh.py
文件职责：
- 验证 TRADER_PLAN_EXPORT 在正式计划落盘后会 best-effort 自动刷新 held_action_score shadow；
- 验证 held_action_score 刷新失败时不会阻断计划导出主链，只会留下 metadata 证据。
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

if TYPE_CHECKING:
    from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import _SchedulerLike


@pytest.fixture(autouse=True)
def _configure_account_snapshot_provider() -> object:
    configure_account_snapshot_service(AccountSnapshotService)
    yield
    clear_configured_account_snapshot_service_for_tests()


class _Scheduler:
    def __init__(self) -> None:
        self.logger = logging.getLogger("test_scheduler_trader_plan_export_held_action_refresh")
        self.completed_tasks: dict[str, DataUpdateTask] = {}
        self.config = SimpleNamespace(history_dir="runtime_data/history")

    def _execute_signal_generation(self, task: DataUpdateTask, trace_id: str) -> bool:
        _ = task, trace_id
        return True


def _scheduler_like(scheduler: _Scheduler) -> _SchedulerLike:
    return cast("_SchedulerLike", scheduler)


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return value


def _prepare_common_monkeypatches(monkeypatch: pytest.MonkeyPatch) -> None:
    apply_basic_trader_plan_export_monkeypatches(
        monkeypatch,
        summary_csv_path="reports/trader_plans/2026-03-31/summary.csv",
    )
    monkeypatch.setattr(
        "zservices.accounting.account_snapshot_service.AccountSnapshotService.try_build_account_config",
        lambda self, **kwargs: {"total_value": 100000.0, "cash": 100000.0, "positions": {}},
    )


def test_execute_trader_plan_export_refreshes_held_action_score_shadow(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _prepare_common_monkeypatches(monkeypatch)

    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-03-31"
    plan_dir.mkdir(parents=True, exist_ok=True)
    plan_path = plan_dir / "trading_plan_default.json"
    plan_path.write_text(
        json.dumps(
            {
                "plan_metadata": {"trader_type": "default"},
                "trading_plan": {"status": "no_signals", "orders": []},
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

    captured: dict[str, object] = {}

    def _fake_generate(**kwargs: Any) -> dict[str, object]:
        captured.update(kwargs)
        return {
            "status": "ok",
            "as_of_date": "2026-03-31",
            "generated_at": "2026-04-18T08:30:00+00:00",
            "evidence_mode": "shadow",
            "formal_use_allowed": False,
            "rl_visibility": "readonly_candidate",
            "summary": {
                "headline": "latest 1/4 个 trader 已有 held_action_score 影子读板；held_action_count=2",
                "available_trader_count": 1,
                "held_action_count": 2,
                "latest_plan_dir": "reports/trader_plans/2026-03-31",
            },
        }

    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service.generate_held_action_score_report",
        _fake_generate,
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_formal_candidate_evidence_service.generate_held_action_formal_candidate_evidence",
        lambda **kwargs: {
            "status": "ok",
            "summary": {"headline": "formal candidate evidence ok"},
            "totals": {
                "dates_scanned": 3,
                "held_action_count": 2,
                "formal_candidate_allowed_count": 1,
            },
            "artifacts": {"last_path": "runtime_data/tmp/held_action_formal_candidate_evidence_last.json"},
        },
    )

    task = build_trader_plan_export_task(
        task_id="plan_held_ok",
        as_of_date="2026-03-31",
        plan_output_root="reports/trader_plans",
        accounting_health_gate_enabled=False,
    )

    ok = execute_trader_plan_export(_scheduler_like(_Scheduler()), task, "trace-held-1")

    assert ok is True
    assert str(captured["reports_root"]) == "reports\\trader_plans" or str(captured["reports_root"]) == "reports/trader_plans"
    assert captured["as_of_date"] == "2026-03-31"
    refresh = _require_mapping(task.metadata["held_action_score_refresh"])
    assert refresh["status"] == "ok"
    assert refresh["trigger_reason"] == "trader_plan_export_plan_files_persisted"
    assert refresh["plan_files"] == 1
    assert refresh["reports_root"] == "reports/trader_plans"
    assert refresh["formal_use_allowed"] is False
    evidence_refresh = _require_mapping(task.metadata["held_action_formal_candidate_evidence_refresh"])
    assert evidence_refresh["status"] == "ok"
    assert evidence_refresh["trigger_reason"] == "trader_plan_export_plan_files_persisted"
    assert evidence_refresh["held_action_count"] == 2
    assert evidence_refresh["formal_candidate_allowed_count"] == 1
    assert evidence_refresh["formal_use_allowed"] is False


def test_execute_trader_plan_export_held_action_refresh_failure_does_not_block_mainline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _prepare_common_monkeypatches(monkeypatch)

    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-03-31"
    plan_dir.mkdir(parents=True, exist_ok=True)
    plan_path = plan_dir / "trading_plan_default.json"
    plan_path.write_text(
        json.dumps(
            {
                "plan_metadata": {"trader_type": "default"},
                "trading_plan": {"status": "no_signals", "orders": []},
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
    monkeypatch.setattr(
        "zservices.preflight.held_action_score_report_service.generate_held_action_score_report",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("held shadow boom")),
    )
    monkeypatch.setattr(
        "zservices.preflight.held_action_formal_candidate_evidence_service.generate_held_action_formal_candidate_evidence",
        lambda **kwargs: (_ for _ in ()).throw(RuntimeError("formal candidate evidence boom")),
    )

    task = build_trader_plan_export_task(
        task_id="plan_held_fail",
        as_of_date="2026-03-31",
        plan_output_root="reports/trader_plans",
        accounting_health_gate_enabled=False,
    )

    ok = execute_trader_plan_export(_scheduler_like(_Scheduler()), task, "trace-held-2")

    assert ok is True
    refresh = _require_mapping(task.metadata["held_action_score_refresh"])
    assert refresh["status"] == "held_action_score_refresh_failed"
    assert refresh["trigger_reason"] == "trader_plan_export_plan_files_persisted"
    assert refresh["producer_task_type"] == "trader_plan_export"
    assert refresh["formal_use_allowed"] is False
    assert "held shadow boom" in str(refresh.get("error") or "")
    evidence_refresh = _require_mapping(task.metadata["held_action_formal_candidate_evidence_refresh"])
    assert evidence_refresh["status"] == "held_action_formal_candidate_evidence_refresh_failed"
    assert evidence_refresh["trigger_reason"] == "trader_plan_export_plan_files_persisted"
    assert evidence_refresh["producer_task_type"] == "trader_plan_export"
    assert evidence_refresh["formal_use_allowed"] is False
    assert "formal candidate evidence boom" in str(evidence_refresh.get("error") or "")
