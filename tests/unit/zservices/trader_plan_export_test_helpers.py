"""
文件路径：tests/unit/zservices/trader_plan_export_test_helpers.py
文件名：trader_plan_export_test_helpers.py
文件职责：为 TRADER_PLAN_EXPORT 相关单测提供最小统一任务 metadata/helper，避免门禁演进后测试前提脑裂。
"""

from __future__ import annotations

from typing import Any

from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType, TaskPriority


def build_trader_plan_export_metadata(
    *,
    as_of_date: str,
    plan_output_root: str | None = None,
    accounting_health_gate_enabled: bool | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "as_of_date": str(as_of_date),
    }
    if plan_output_root is not None:
        meta["plan_output_root"] = str(plan_output_root)
    if accounting_health_gate_enabled is not None:
        meta["accounting_health_gate_enabled"] = bool(accounting_health_gate_enabled)
    if isinstance(extra, dict):
        meta.update(extra)
    return meta


def build_trader_plan_export_task(
    *,
    task_id: str,
    as_of_date: str,
    plan_output_root: str | None = None,
    accounting_health_gate_enabled: bool | None = None,
    priority: TaskPriority = TaskPriority.LOW,
    extra_metadata: dict[str, Any] | None = None,
) -> DataUpdateTask:
    return DataUpdateTask(
        task_id=str(task_id),
        task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
        priority=priority,
        metadata=build_trader_plan_export_metadata(
            as_of_date=as_of_date,
            plan_output_root=plan_output_root,
            accounting_health_gate_enabled=accounting_health_gate_enabled,
            extra=extra_metadata,
        ),
    )


def apply_basic_trader_plan_export_monkeypatches(
    monkeypatch: Any,
    *,
    summary_csv_path: str,
    account_config: dict[str, Any] | None = None,
    paper_feedback_result: dict[str, Any] | None = None,
    paper_trading_last_result: dict[str, Any] | None = None,
) -> None:
    monkeypatch.setattr(
        "zservices.trading.formal_daily_execution_service.execute_formal_plan_for_date",
        lambda **kwargs: {
            "status": "skipped",
            "reason": "isolated_trader_plan_export_test",
            "execution_date": kwargs.get("execution_date"),
        },
    )
    monkeypatch.setattr(
        "zservices.preflight.local_data_coverage_service.ensure_local_stock_daily_covers_trading_day_window",
        lambda **kwargs: {"status": "ok", "excluded_symbols": []},
    )
    monkeypatch.setattr(
        "zservices.accounting.account_snapshot_service.AccountSnapshotService.try_build_account_config",
        lambda self, as_of_date: dict(account_config or {"source": "test", "equity": 100000.0}),
    )
    monkeypatch.setattr(
        "zservices.preflight.paper_trading_feedback_service.generate_paper_trading_feedback_report",
        lambda **kwargs: dict(paper_feedback_result or {"status": "ok"}),
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._persist_trader_plan_summary_snapshot",
        lambda *args, **kwargs: None,
    )
    monkeypatch.setattr(
        "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export._write_summary_csv",
        lambda **kwargs: str(summary_csv_path),
    )
    if paper_trading_last_result is not None:
        monkeypatch.setattr(
            "zservices.trading.trading_plan_offline_evaluation_service.generate_paper_trading_last_report",
            lambda **kwargs: dict(paper_trading_last_result),
        )
