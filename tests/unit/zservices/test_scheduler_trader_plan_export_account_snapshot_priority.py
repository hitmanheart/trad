"""
文件路径：tests/unit/zservices/test_scheduler_trader_plan_export_account_snapshot_priority.py
文件名：test_scheduler_trader_plan_export_account_snapshot_priority.py
文件职责：
- 回归保护：TRADER_PLAN_EXPORT 必须先从正式账户快照 SSOT 派生 account_config；
  后续 paper 报告只作为监控产物刷新，不得参与正式账户解析。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

import pytest

from zservices.accounting.account_snapshot_service import (
    AccountSnapshotService,
    clear_configured_account_snapshot_service_for_tests,
    configure_account_snapshot_service,
)
from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import execute_trader_plan_export
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType

if TYPE_CHECKING:
    from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import _SchedulerLike


@pytest.fixture(autouse=True)
def _configure_account_snapshot_provider() -> object:
    configure_account_snapshot_service(AccountSnapshotService)
    yield
    clear_configured_account_snapshot_service_for_tests()


@pytest.fixture(autouse=True)
def _skip_formal_daily_execution_for_scheduler_account_tests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """These cases isolate account resolution after the formal execution stage."""
    monkeypatch.setattr(
        "zservices.trading.formal_daily_execution_service.execute_formal_plan_for_date",
        lambda **kwargs: {
            "status": "skipped",
            "reason": "isolated_scheduler_account_test",
            "execution_date": kwargs.get("execution_date"),
        },
    )


def test_only_canonical_plan_output_root_can_advance_formal_account(tmp_path: Path) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import (
        _is_formal_plan_output_root,
    )

    assert _is_formal_plan_output_root("reports/trader_plans") is True
    assert _is_formal_plan_output_root(Path("reports") / "trader_plans") is True
    assert _is_formal_plan_output_root(tmp_path / "isolated_plans") is False


class _Scheduler:
    def __init__(self) -> None:
        self.logger = logging.getLogger("test_scheduler_trader_plan_export_account_snapshot_priority")
        self.completed_tasks: dict[str, DataUpdateTask] = {}
        self.config = SimpleNamespace(history_dir="runtime_data/history")

    def _execute_signal_generation(self, task: DataUpdateTask, trace_id: str) -> bool:
        _ = task, trace_id
        return True


def _scheduler_like(scheduler: _Scheduler) -> _SchedulerLike:
    return cast("_SchedulerLike", scheduler)


@pytest.mark.parametrize("execution_provides_config", [False, True])
def test_execute_trader_plan_export_resolves_snapshot_before_paper_monitor_refresh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    execution_provides_config: bool,
) -> None:
    monkeypatch.chdir(tmp_path)
    accounting_dir = tmp_path / "runtime_data" / "accounting"
    accounting_dir.mkdir(parents=True, exist_ok=True)
    (accounting_dir / "account_epoch.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "epoch_id": "trading_reset_20260618_090000",
                "reset_at": "2026-06-18",
                "initial_capital": 200000.0,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    preflight_calls: list[dict[str, Any]] = []

    def _fake_preflight(**kwargs: Any) -> dict[str, Any]:
        preflight_calls.append(dict(kwargs))
        return {"status": "ok", "excluded_symbols": []}

    monkeypatch.setattr(
        "zservices.preflight.local_data_coverage_service.ensure_local_stock_daily_covers_trading_day_window",
        _fake_preflight,
    )
    monkeypatch.setattr(
        "zservices.preflight.paper_trading_feedback_service.generate_paper_trading_feedback_report",
        lambda **kwargs: {"status": "ok"},
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._persist_trader_plan_summary_snapshot",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._write_summary_csv",
        lambda **kwargs: "reports/trader_plans/2026-06-18/summary.csv",
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._refresh_distribution_t_track_adjustment_after_plan_export",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._refresh_held_action_score_shadow_after_plan_export",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._refresh_held_action_formal_candidate_evidence_after_plan_export",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._run_accounting_health_gate",
        lambda **kwargs: {"enabled": True, "status": "ok", "as_of_date": kwargs.get("as_of_date")},
    )

    captured: dict[str, Any] = {}

    def _fake_collect_plan_files(**kwargs: Any) -> list[str]:
        captured.update(kwargs)
        plan_dir = tmp_path / "reports" / "trader_plans" / "2026-06-18"
        plan_dir.mkdir(parents=True, exist_ok=True)
        plan_path = plan_dir / "trading_plan_default.json"
        plan_path.write_text(
            json.dumps(
                {
                    "plan_metadata": {"trader_type": "default"},
                    "trading_plan": {"status": "no_signals", "orders": [], "total_value": 200000.0},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return [str(plan_path)]

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._collect_plan_files",
        _fake_collect_plan_files,
    )

    account_config = {
        "as_of_date": "2026-06-18",
        "source": "ssot(runtime_data/accounting)",
        "total_value": 200000.0,
        "cash": 200000.0,
        "available_cash": 200000.0,
        "positions": {},
    }
    try_build_calls: list[str] = []
    expected_try_build_calls = [] if execution_provides_config else ["2026-06-18"]
    if execution_provides_config:
        monkeypatch.setattr(
            "zservices.trading.formal_daily_execution_service.execute_formal_plan_for_date",
            lambda **kwargs: {"status": "ok", "execution_date": kwargs["execution_date"], "account_config": account_config},
        )

    def _fake_try_build(self: object, *, as_of_date: str) -> dict[str, Any]:
        if execution_provides_config:
            pytest.fail("Scheduler must consume formal execution config without rematerializing")
        try_build_calls.append(str(as_of_date))
        return dict(account_config)

    monkeypatch.setattr(
        "zservices.accounting.account_snapshot_service.AccountSnapshotService.try_build_account_config",
        _fake_try_build,
    )

    paper_refresh_calls: list[dict[str, Any]] = []

    def _paper_refresh(**kwargs: Any) -> dict[str, Any]:
        assert try_build_calls == expected_try_build_calls
        paper_refresh_calls.append(dict(kwargs))
        return {"status": "ok", "window_end": kwargs.get("window_end")}

    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service.generate_paper_trading_last_report",
        _paper_refresh,
    )

    task = DataUpdateTask(
        task_id="plan_account_snapshot_priority",
        task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
        metadata={
            "as_of_date": "2026-06-18",
            "plan_output_root": "reports/trader_plans",
            "stock_selection_snapshot_paths": {},
        },
    )

    ok = execute_trader_plan_export(_scheduler_like(_Scheduler()), task, "trace-account-snapshot-priority")

    assert ok is True
    assert try_build_calls == expected_try_build_calls
    assert captured["account_config"]["total_value"] == 200000.0
    assert captured["account_config"]["positions"] == {}
    assert task.metadata["account_config_resolution"] == {
        "source": "formal_daily_execution_account" if execution_provides_config else "existing_account_snapshot_ssot",
        "as_of_date": "2026-06-18",
    }
    assert len(paper_refresh_calls) == 1
    assert paper_refresh_calls[0]["window_end"] == "2026-06-18"
    assert preflight_calls[0]["write_report"] is True
    if execution_provides_config:
        assert captured["account_config"] == account_config

    custom_task = DataUpdateTask(
        task_id="plan_custom_preflight_no_shared_write",
        task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
        metadata={
            "as_of_date": "2026-06-18",
            "plan_output_root": "runtime_data/research/custom_trader_plans",
            "stock_selection_snapshot_paths": {},
            "account_config": dict(account_config),
            "accounting_health_gate_enabled": False,
        },
    )

    custom_ok = execute_trader_plan_export(
        _scheduler_like(_Scheduler()),
        custom_task,
        "trace-custom-preflight-no-shared-write",
    )

    assert custom_ok is True
    assert preflight_calls[-1]["write_report"] is False
    assert custom_task.metadata["formal_daily_execution"] == {
        "status": "skipped",
        "reason": "non_formal_plan_output_root",
        "execution_date": "2026-06-18",
        "plan_output_root": "runtime_data/research/custom_trader_plans",
    }


def test_execute_trader_plan_export_fails_closed_when_formal_account_snapshot_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    monkeypatch.setattr(
        "zservices.preflight.local_data_coverage_service.ensure_local_stock_daily_covers_trading_day_window",
        lambda **kwargs: {"status": "ok", "excluded_symbols": []},
    )

    def _missing_account_snapshot(self: object, *, as_of_date: str) -> None:
        _ = as_of_date
        return None

    monkeypatch.setattr(
        "zservices.accounting.account_snapshot_service.AccountSnapshotService.try_build_account_config",
        _missing_account_snapshot,
    )

    def _unexpected_paper_refresh(**kwargs: Any) -> dict[str, Any]:
        raise AssertionError("should_not_refresh_paper_trading_when_formal_account_snapshot_missing")

    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service.generate_paper_trading_last_report",
        _unexpected_paper_refresh,
    )

    task = DataUpdateTask(
        task_id="plan_account_snapshot_missing",
        task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
        metadata={
            "as_of_date": "2026-06-19",
            "plan_output_root": "reports/trader_plans",
            "stock_selection_snapshot_paths": {},
        },
    )

    ok = execute_trader_plan_export(_scheduler_like(_Scheduler()), task, "trace-account-snapshot-missing")

    assert ok is False
    assert "account_config_missing" in str(task.error_message or "")


def test_execute_trader_plan_export_fails_closed_when_formal_history_reconciliation_required(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A legacy formal fill without plan identity must stop the daily plan export."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "zservices.preflight.local_data_coverage_service.ensure_local_stock_daily_covers_trading_day_window",
        lambda **kwargs: {"status": "ok", "excluded_symbols": []},
    )
    monkeypatch.setattr(
        "zservices.trading.formal_daily_execution_service.execute_formal_plan_for_date",
        lambda **kwargs: (_ for _ in ()).throw(
            RuntimeError(
                "formal_daily_execution_history_reconciliation_required:"
                "legacy_official_fill_count=3"
            )
        ),
    )

    def _unexpected_collect_plan_files(**kwargs: Any) -> list[str]:
        raise AssertionError("should_not_generate_plan_before_history_reconciliation")

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._collect_plan_files",
        _unexpected_collect_plan_files,
    )

    task = DataUpdateTask(
        task_id="plan_history_reconciliation_required",
        task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
        metadata={
            "as_of_date": "2026-06-19",
            "plan_output_root": "reports/trader_plans",
            "stock_selection_snapshot_paths": {},
        },
    )

    ok = execute_trader_plan_export(_scheduler_like(_Scheduler()), task, "trace-history-reconciliation")

    assert ok is False
    assert "formal_daily_execution_history_reconciliation_required" in str(task.error_message or "")


def test_execute_trader_plan_export_fails_closed_when_accounting_health_gate_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    monkeypatch.setattr(
        "zservices.preflight.local_data_coverage_service.ensure_local_stock_daily_covers_trading_day_window",
        lambda **kwargs: {"status": "ok", "excluded_symbols": []},
    )
    account_config_calls: list[str] = []

    def _fake_try_build_account_config(self: object, *, as_of_date: str) -> dict[str, Any]:
        account_config_calls.append(str(as_of_date))
        if len(account_config_calls) == 1:
            return {
                "as_of_date": as_of_date,
                "source": "ssot(runtime_data/accounting)",
                "total_value": 200000.0,
                "cash": 100000.0,
                "available_cash": 100000.0,
                "positions": {"600900.SH": {"shares": 1000.0, "cost_price": 26.95}},
            }
        return {
            "as_of_date": as_of_date,
            "source": "ssot(runtime_data/accounting)",
            "total_value": 201000.0,
            "cash": 127410.0,
            "available_cash": 127410.0,
            "positions": {},
        }

    monkeypatch.setattr(
        "zservices.accounting.account_snapshot_service.AccountSnapshotService.try_build_account_config",
        _fake_try_build_account_config,
    )

    def _failed_gate(**kwargs: Any) -> dict[str, Any]:
        raise RuntimeError(
            "accounting_health_gate_failed: "
            f"as_of_date={kwargs.get('as_of_date')} failures=['account_snapshot_seat_cash_by_id_missing']"
        )

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._run_accounting_health_gate",
        _failed_gate,
    )

    def _unexpected_collect_plan_files(**kwargs: Any) -> list[str]:
        raise AssertionError("should_not_generate_plan_when_accounting_health_gate_fails")

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._collect_plan_files",
        _unexpected_collect_plan_files,
    )

    task = DataUpdateTask(
        task_id="plan_accounting_health_gate_failed",
        task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
        metadata={
            "as_of_date": "2026-06-19",
            "plan_output_root": "reports/trader_plans",
            "stock_selection_snapshot_paths": {},
        },
    )

    ok = execute_trader_plan_export(_scheduler_like(_Scheduler()), task, "trace-accounting-health-gate")

    assert ok is False
    assert "accounting_health_gate_failed" in str(task.error_message or "")
    accounting_health_gate = task.metadata["accounting_health_gate"]
    assert isinstance(accounting_health_gate, dict)
    assert accounting_health_gate["status"] == "fail"


@pytest.mark.parametrize("have_final", [False, True])
def test_read_only_export_does_not_create_plan_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    have_final: bool,
) -> None:
    monkeypatch.chdir(tmp_path)
    day = "2026-06-19"
    plan = Path("reports/trader_plans") / day / "trading_plan_final.json"
    if have_final:
        plan.parent.mkdir(parents=True)
        plan.write_text("{}", encoding="utf-8")
    handoffs: list[Path] = []

    def prepare(*, project_root: Path, formal_plan_path: str, **_: object) -> dict[str, str]:
        source = project_root / formal_plan_path
        assert source.read_text(encoding="utf-8") == "{}"
        handoffs.append(source)
        return {"status": "ready"}

    monkeypatch.setattr(
        "zservices.preflight.local_data_coverage_service.ensure_local_stock_daily_covers_trading_day_window",
        lambda **_: {"status": "ok", "excluded_symbols": []},
    )
    monkeypatch.setattr(
        "zservices.preflight.ai_trading_decision_exchange_service.load_ai_trading_decision_policy",
        lambda **_: {"enabled": True},
    )
    monkeypatch.setattr(
        "zservices.preflight.ai_trading_decision_shadow_service.prepare_ai_trading_decision_shadow_day",
        prepare,
    )
    task = DataUpdateTask(
        task_id="read-only-plan-directory",
        task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
        metadata={"as_of_date": day, "plan_generation": {"mode": "read_only"}},
    )

    assert execute_trader_plan_export(_scheduler_like(_Scheduler()), task, "trace-read-only")

    summary = task.metadata["trader_plan_summary"]
    shadow = task.metadata["ai_trading_decision_shadow"]
    assert isinstance(summary, dict)
    assert isinstance(shadow, dict)
    assert summary["has_plan"] is have_final
    assert plan.parent.exists() is have_final
    if have_final:
        assert handoffs == [tmp_path / plan]
        assert shadow["status"] == "ready"
    else:
        assert not handoffs
        assert shadow["blockers"] == ["formal_plan_missing_or_invalid"]


def test_execute_trader_plan_export_refreshes_read_only_paper_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    monkeypatch.setattr(
        "zservices.preflight.local_data_coverage_service.ensure_local_stock_daily_covers_trading_day_window",
        lambda **kwargs: {"status": "ok", "excluded_symbols": []},
    )
    monkeypatch.setattr(
        "zservices.preflight.paper_trading_feedback_service.generate_paper_trading_feedback_report",
        lambda **kwargs: {"status": "ok"},
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._persist_trader_plan_summary_snapshot",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._write_summary_csv",
        lambda **kwargs: "reports/trader_plans/2026-06-19/summary.csv",
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._refresh_distribution_t_track_adjustment_after_plan_export",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._refresh_held_action_score_shadow_after_plan_export",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._refresh_held_action_formal_candidate_evidence_after_plan_export",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._run_accounting_health_gate",
        lambda **kwargs: {"enabled": True, "status": "ok", "as_of_date": kwargs.get("as_of_date")},
    )
    account_config_calls: list[str] = []

    def _fake_try_build_account_config(self: object, *, as_of_date: str) -> dict[str, Any]:
        account_config_calls.append(str(as_of_date))
        if len(account_config_calls) == 1:
            return {
                "as_of_date": as_of_date,
                "source": "ssot(runtime_data/accounting)",
                "total_value": 200000.0,
                "cash": 100000.0,
                "available_cash": 100000.0,
                "positions": {"600900.SH": {"shares": 1000.0, "cost_price": 26.95}},
            }
        return {
            "as_of_date": as_of_date,
            "source": "ssot(runtime_data/accounting)",
            "total_value": 201000.0,
            "cash": 127410.0,
            "available_cash": 127410.0,
            "positions": {},
        }

    monkeypatch.setattr(
        "zservices.accounting.account_snapshot_service.AccountSnapshotService.try_build_account_config",
        _fake_try_build_account_config,
    )

    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-06-19"
    plan_dir.mkdir(parents=True, exist_ok=True)
    plan_path = plan_dir / "trading_plan_default.json"
    plan_path.write_text(
        json.dumps(
            {
                "plan_metadata": {"trader_type": "default", "as_of_date": "2026-06-19"},
                "trading_plan": {"status": "ok", "orders": []},
                "signals": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    collect_calls: list[dict[str, Any]] = []

    def _fake_collect_plan_files(**kwargs: Any) -> list[str]:
        collect_calls.append(dict(kwargs))
        return [str(plan_path)]

    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._collect_plan_files",
        _fake_collect_plan_files,
    )

    captured: dict[str, Any] = {}

    def _fake_paper_refresh(**kwargs: Any) -> dict[str, Any]:
        captured.update(kwargs)
        paper_last = tmp_path / "runtime_data" / "paper_trading_last.json"
        paper_last.parent.mkdir(parents=True, exist_ok=True)
        paper_last.write_text(
            json.dumps({"window_end": "2026-06-19", "status": "ok"}, ensure_ascii=False),
            encoding="utf-8",
        )
        return {"status": "ok", "window_end": kwargs.get("window_end")}

    monkeypatch.setattr(
        "zservices.trading.trading_plan_offline_evaluation_service.generate_paper_trading_last_report",
        _fake_paper_refresh,
    )

    task = DataUpdateTask(
        task_id="plan_paper_refresh_with_formal_ledger_write",
        task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
        metadata={
            "as_of_date": "2026-06-19",
            "plan_output_root": "reports/trader_plans",
            "stock_selection_snapshot_paths": {},
        },
    )

    ok = execute_trader_plan_export(_scheduler_like(_Scheduler()), task, "trace-paper-refresh-with-ledger-write")

    assert ok is True
    assert captured["window_end"] == "2026-06-19"
    assert captured["write"] is True
    assert "allow_account_ledger_write" not in captured
    assert len(collect_calls) == 1
    assert collect_calls[0]["account_config"]["positions"] == {
        "600900.SH": {"shares": 1000.0, "cost_price": 26.95}
    }
    assert "post_account_materialization_plan_regeneration" not in task.metadata
