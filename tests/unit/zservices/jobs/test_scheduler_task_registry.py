"""
文件路径：tests/unit/zservices/jobs/test_scheduler_task_registry.py
文件名：test_scheduler_task_registry.py
文件职责：验证 SchedulerTaskRegistry 在不改变旧 task_type -> handler 语义的前提下，能独立构建注册表。
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from typing import TypeGuard

import pytest

from share.types import TaskStatus
from zservices.jobs.data_update_scheduler.scheduler_task_registry import (
    SchedulerTaskRegistry,
)
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType


def _is_json_dict(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(key, str) for key in value)


class _Host:
    def _handle_stock_price_update(self, task: object, context: object) -> None:
        return None

    def _handle_stock_basic_refresh(self, task: object, context: object) -> None:
        return None

    def _handle_share_capital_update(self, task: object, context: object) -> None:
        return None

    def _handle_news_data_update(self, task: object, context: object) -> None:
        return None

    def _handle_index_update(self, task: object, context: object) -> None:
        return None

    def _handle_financial_data_update(self, task: object, context: object) -> None:
        return None

    def _handle_trading_calendar_update(self, task: object, context: object) -> None:
        return None

    def _handle_daily_basic_update(self, task: object, context: object) -> None:
        return None

    def _execute_stock_pool_update(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_fundamental_analysis(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_stock_selection(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_signal_generation(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_stock_behavior_weekly_prepare(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_lgbm_weekly_training(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_trader_plan_export(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_d1d2_evidence_check(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_rl_training_task(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_market_env_training_task(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_training_schedule_runner_task(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_candidate_generation_governance(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_trading_plan_offline_eval(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_trade_gate_offline_compare(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_position_sizing_mode_offline_compare(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_max_position_size_offline_compare(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_exit_policy_offline_compare(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_phase0_offline_compare(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_trading_policy_tuning_batch(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_weekly_governance_review(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_market_env_regime_similarity(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_trading_plan_briefing(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_review_case_pack(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_trading_account_reset(self, task: object, trace_id: str) -> bool:
        return True

    def _execute_trading_account_cash_event(self, task: object, trace_id: str) -> bool:
        return True


def test_task_registry_builds_cognitive_task_handlers() -> None:
    registry = SchedulerTaskRegistry(host=_Host())
    handlers = registry.build_task_handlers()

    expected_task_types = {
        DataUpdateTaskType.MARKET_ENV_REGIME_SIMILARITY,
        DataUpdateTaskType.TRADING_PLAN_BRIEFING,
        DataUpdateTaskType.REVIEW_CASE_PACK,
        DataUpdateTaskType.TRADING_ACCOUNT_CASH_EVENT,
    }
    for task_type in expected_task_types:
        assert task_type in handlers

    assert expected_task_types.issubset(set(handlers))


def test_candidate_generation_governance_registry_and_wrapper_use_new_module_name() -> None:
    registry = SchedulerTaskRegistry(host=_Host())
    handlers = registry.build_task_handlers()
    scheduler_training_mixin = Path(
        "zservices/jobs/data_update_scheduler/scheduler_training_mixin.py"
    ).read_text(encoding="utf-8")

    assert DataUpdateTaskType.CANDIDATE_GENERATION_GOVERNANCE in handlers
    assert "_execute_candidate_generation_governance" in scheduler_training_mixin
    assert "scheduler_training_mixin_candidate_generation_governance" in scheduler_training_mixin
    assert "scheduler_training_mixin_moe_training" not in scheduler_training_mixin


def test_scheduler_readout_handler_import_surface_stays_allowlisted() -> None:
    root = Path(__file__).resolve().parents[4]
    allowed_by_module = {
        "zservices.jobs.data_update_scheduler.scheduler_d1d2_evidence_check": {
            Path("zservices/jobs/data_update_scheduler/scheduler_d1d2_evidence_check.py"),
            Path("zservices/jobs/data_update_scheduler/scheduler_selection_mixin.py"),
        },
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_candidate_generation_governance": {
            Path(
                "zservices/jobs/data_update_scheduler/"
                "scheduler_training_mixin_modules/scheduler_training_mixin_candidate_generation_governance.py"
            ),
            Path("zservices/jobs/data_update_scheduler/scheduler_training_mixin.py"),
        },
        "zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_cognitive": {
            Path(
                "zservices/jobs/data_update_scheduler/"
                "scheduler_training_mixin_modules/scheduler_training_mixin_cognitive.py"
            ),
            Path("zservices/jobs/data_update_scheduler/scheduler_training_mixin.py"),
        },
    }
    scan_roots = [
        root / "tools",
        root / "zservices",
        root / "zui",
    ]

    violations: list[str] = []
    for scan_root in scan_roots:
        if not scan_root.exists():
            continue
        for path in sorted(scan_root.rglob("*.py")):
            relative_path = path.relative_to(root)
            src = path.read_text(encoding="utf-8", errors="ignore")
            if not any(module in src for module in allowed_by_module):
                continue

            tree = ast.parse(src, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        module = alias.name
                        if module in allowed_by_module and relative_path not in allowed_by_module[module]:
                            violations.append(f"{relative_path.as_posix()}: import {module}")
                elif isinstance(node, ast.ImportFrom) and node.module in allowed_by_module:
                    module = str(node.module)
                    if relative_path not in allowed_by_module[module]:
                        violations.append(f"{relative_path.as_posix()}: from {module} import ...")

    assert not violations, (
        "scheduler readout/diagnostics handlers 只能由 scheduler thin wrapper 接入；"
        "工具、UI 或其它服务不得绕过正式 scheduler 直接调用这些 handler。\n"
        + "\n".join(violations)
    )


class _FailStockSelectionHost(_Host):
    def _execute_stock_selection(self, task: object, trace_id: str) -> bool:
        if isinstance(task, DataUpdateTask):
            task.error_message = "selection failed"
        return False


class _StaleImportTraderPlanHost(_Host):
    def __init__(self) -> None:
        self.calls = 0

    def _execute_trader_plan_export(self, task: object, trace_id: str) -> bool:
        _ = (task, trace_id)
        self.calls += 1
        if self.calls == 1:
            raise ImportError(
                "cannot import name 'exec_diag_from_result' from "
                "'zservices.trading.trading_plan_generation_shared'"
            )
        return True


def test_task_registry_business_handler_raises_when_execute_returns_false() -> None:
    registry = SchedulerTaskRegistry(host=_FailStockSelectionHost())
    handlers = registry.build_task_handlers()
    task = DataUpdateTask(task_id="stock-selection-fail", task_type=DataUpdateTaskType.STOCK_SELECTION)
    context = SimpleNamespace(metadata={"trace_id": "trace-1"})

    with pytest.raises(RuntimeError, match="selection failed"):
        handlers[DataUpdateTaskType.STOCK_SELECTION](task, context)


class _SkipTrainingHost(_Host):
    def _execute_lgbm_weekly_training(self, task: object, trace_id: str) -> bool:
        _ = trace_id
        if isinstance(task, DataUpdateTask):
            task.status = TaskStatus.SKIPPED
            task.error_message = "adjusted_price_candidate_required"
        return False


def test_task_registry_preserves_intentional_skipped_business_task() -> None:
    registry = SchedulerTaskRegistry(host=_SkipTrainingHost())
    handlers = registry.build_task_handlers()
    task = DataUpdateTask(
        task_id="lgbm-weekly-waiting-for-candidate",
        task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
    )
    context = SimpleNamespace(metadata={"trace_id": "trace-skip"})

    handlers[DataUpdateTaskType.LGBM_WEEKLY_TRAINING](task, context)

    assert task.status == TaskStatus.SKIPPED
    assert task.error_message == "adjusted_price_candidate_required"


def test_trader_plan_export_retries_once_after_stale_import(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_task_registry as registry_mod

    refresh_calls: list[bool] = []
    monkeypatch.setattr(
        registry_mod,
        "_refresh_trader_plan_export_imports",
        lambda: refresh_calls.append(True),
    )
    host = _StaleImportTraderPlanHost()
    registry = SchedulerTaskRegistry(host=host)
    handlers = registry.build_task_handlers()
    task = DataUpdateTask(task_id="trader-plan-export", task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT)
    context = SimpleNamespace(metadata={"trace_id": "trace-1"})

    handlers[DataUpdateTaskType.TRADER_PLAN_EXPORT](task, context)

    assert host.calls == 2
    assert refresh_calls == [True]
    stale_import_recovery = task.metadata["stale_import_recovery"]
    assert _is_json_dict(stale_import_recovery)
    assert stale_import_recovery["status"] == "retried_after_refresh"
