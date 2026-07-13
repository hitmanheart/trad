"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_trading_account_reset.py
文件名：scheduler_trading_account_reset.py
文件职责：DataUpdateScheduler 的纸面账户完整重置任务执行入口；复用 accounting 重置服务与 TRADER_PLAN_EXPORT 正式导出链。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Protocol

from .state_store import DataUpdateTask
from .task_defs import DataUpdateTaskType, TaskPriority

JsonDict = dict[str, object]


class _SchedulerLogger(Protocol):
    def info(self, msg: str, *args: object, **kwargs: object) -> None: ...

    def warning(self, msg: str, *args: object, **kwargs: object) -> None: ...

    def error(self, msg: str, *args: object, **kwargs: object) -> None: ...


class _TradingAccountResetScheduler(Protocol):
    logger: _SchedulerLogger

    def execute_trader_plan_export(self, task: DataUpdateTask, trace_id: str) -> bool: ...

    def _execute_trader_plan_export(self, task: DataUpdateTask, trace_id: str) -> bool: ...


def _execute_trader_plan_export(
    scheduler: _TradingAccountResetScheduler,
    task: DataUpdateTask,
    trace_id: str,
) -> bool:
    execute = getattr(scheduler, "execute_trader_plan_export", None)
    if callable(execute):
        return bool(execute(task, trace_id))
    return bool(scheduler._execute_trader_plan_export(task, trace_id))  # noqa: SLF001 - compatibility with existing scheduler fakes


def _parse_iso_date(value: str) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def _json_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _metadata_float(value: object, default: float) -> float:
    candidate = value or default
    if not isinstance(candidate, (int, float, str)):
        raise TypeError("trading account reset initial_capital must be int, float, or str")
    return float(candidate)


def _resolve_initial_export_snapshot(*, reset_at: str) -> JsonDict:
    snapshot_dir = Path("runtime_data") / "stock_selection_history"
    if not snapshot_dir.exists():
        return {
            "status": "waiting_for_stock_selection_snapshot_on_or_after_reset_at",
            "reason": "stock_selection_history_missing",
            "reset_at": str(reset_at),
        }

    exact = snapshot_dir / f"{reset_at}_stock_selection_by_trader.json"
    candidates = [exact] if exact.exists() else sorted(snapshot_dir.glob("*_stock_selection_by_trader.json"))
    if not candidates:
        return {
            "status": "waiting_for_stock_selection_snapshot_on_or_after_reset_at",
            "reason": "stock_selection_snapshot_missing",
            "reset_at": str(reset_at),
        }

    snapshot_path = candidates[-1]
    from zservices.preflight.local_data_coverage_service import (
        resolve_effective_as_of_date_from_snapshot_paths,
    )

    snapshot_as_of, diag = resolve_effective_as_of_date_from_snapshot_paths(
        snapshot_paths={"runtime_history": snapshot_path.as_posix()},
    )
    diag_payload = _json_dict(diag)
    if str(diag_payload.get("status") or "").lower() == "error":
        raise RuntimeError(f"stock_selection_snapshot_as_of_date_mismatch:{diag}")
    if not snapshot_as_of:
        return {
            "status": "waiting_for_stock_selection_snapshot_on_or_after_reset_at",
            "reason": "stock_selection_snapshot_missing_as_of_date",
            "reset_at": str(reset_at),
            "snapshot_path": snapshot_path.as_posix(),
            "snapshot_resolution": diag_payload,
        }

    reset_day = _parse_iso_date(str(reset_at))
    snapshot_day = _parse_iso_date(str(snapshot_as_of))
    if reset_day is not None and snapshot_day is not None and snapshot_day < reset_day:
        return {
            "status": "waiting_for_stock_selection_snapshot_on_or_after_reset_at",
            "reason": "latest_stock_selection_snapshot_before_reset_at",
            "reset_at": str(reset_at),
            "latest_snapshot_as_of_date": str(snapshot_as_of),
            "latest_snapshot_path": snapshot_path.as_posix(),
            "snapshot_resolution": diag_payload,
        }

    return {
        "status": "ready",
        "reset_at": str(reset_at),
        "export_as_of_date": str(snapshot_as_of),
        "snapshot_as_of_date": str(snapshot_as_of),
        "snapshot_path": snapshot_path.as_posix(),
        "snapshot_resolution": diag_payload,
    }


def execute_trading_account_reset(
    scheduler: _TradingAccountResetScheduler,
    task: DataUpdateTask,
    trace_id: str,
) -> bool:
    logger = scheduler.logger
    try:
        from zservices.accounting.trading_account_reset_service import (
            execute_trading_account_reset as _execute_reset,
        )

        metadata = task.metadata if isinstance(task.metadata, dict) else {}
        reset_at = str(metadata.get("reset_at") or "").strip()
        initial_capital = _metadata_float(metadata.get("initial_capital"), 200000.0)
        reason = str(metadata.get("reason") or "").strip()
        request_id = str(metadata.get("request_id") or "").strip()
        logger.info("[%s] 开始纸面账户完整重置: reset_at=%s", trace_id, reset_at)

        result = _execute_reset(
            reset_at=reset_at,
            initial_capital=initial_capital,
            reason=reason,
            request_id=request_id,
        )
        task.metadata["trading_account_reset"] = {
            key: value for key, value in result.items() if key != "account_config"
        }

        account_config = result.get("account_config") if isinstance(result.get("account_config"), dict) else None
        if not isinstance(account_config, dict):
            raise RuntimeError("reset_account_config_missing")

        snapshot_candidate = _resolve_initial_export_snapshot(reset_at=str(reset_at))
        task.metadata["trading_account_reset_initial_export_preflight"] = dict(snapshot_candidate)
        if str(snapshot_candidate.get("status") or "") != "ready":
            task.metadata["trading_account_reset_initial_export"] = {
                "status": "waiting_for_stock_selection_snapshot",
                "reason": str(snapshot_candidate.get("reason") or ""),
                "reset_at": str(reset_at),
                "latest_snapshot_as_of_date": str(snapshot_candidate.get("latest_snapshot_as_of_date") or ""),
                "latest_snapshot_path": str(snapshot_candidate.get("latest_snapshot_path") or ""),
            }
            logger.warning(
                "[%s] 纸面账户重置已完成，但首批正式计划等待真实选股快照: %s",
                trace_id,
                json.dumps(snapshot_candidate, ensure_ascii=False),
            )
            return True

        export_as_of_date = str(snapshot_candidate.get("export_as_of_date") or reset_at)
        snapshot_path = str(snapshot_candidate.get("snapshot_path") or "")
        export_task = DataUpdateTask(
            task_id=f"{task.task_id}_initial_trader_plan_export",
            task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
            priority=TaskPriority.HIGH,
            max_retries=1,
            metadata={
                "workflow_id": f"{task.task_id}_initial_export",
                "as_of_date": str(export_as_of_date),
                "gate_version_id": "gate_v1_preview",
                "prefer_governed_output": False,
                "accounting_health_gate_enabled": True,
                "trade_executability_snapshot_gate_enabled": True,
                "plan_output_root": "reports/trader_plans",
                "plan_generation": {"mode": "force_regenerate"},
                "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                "account_config": account_config,
                "account_epoch_reset_at": str(reset_at),
                "account_config_source": "trading_account_reset_seed",
                "request_id": request_id,
                "request_source": str(metadata.get("request_source") or ""),
                "trading_account_reset_initial_export": True,
            },
        )
        if snapshot_path:
            export_task.metadata["stock_selection_snapshot_paths"] = {"runtime_history": snapshot_path}

        if not _execute_trader_plan_export(scheduler, export_task, trace_id):
            task.metadata["trading_account_reset_initial_export"] = {
                "status": "error",
                "error": str(export_task.error_message or "trader_plan_export_failed"),
            }
            raise RuntimeError(str(export_task.error_message or "trader_plan_export_failed"))

        plan_root = Path("reports") / "trader_plans"
        plan_dirs = sorted([p.name for p in plan_root.iterdir() if p.is_dir()]) if plan_root.exists() else []
        task.metadata["trading_account_reset_initial_export"] = {
            "status": "ok",
            "as_of_date": str(export_as_of_date),
            "account_epoch_reset_at": str(reset_at),
            "snapshot_as_of_date": str(snapshot_candidate.get("snapshot_as_of_date") or ""),
            "plan_dirs": plan_dirs,
            "export_metadata": dict(export_task.metadata),
        }
        logger.info(
            "[%s] 纸面账户完整重置完成: %s",
            trace_id,
            json.dumps(
                {
                    "epoch_id": result.get("epoch_id"),
                    "reset_at": result.get("reset_at"),
                    "archive_root": result.get("archive_root"),
                    "plan_dirs": plan_dirs,
                },
                ensure_ascii=False,
            ),
        )
        return True
    except Exception as exc:
        task.error_message = str(exc)
        logger.error("[%s] 纸面账户完整重置失败: %s", trace_id, exc, exc_info=True)
        return False


__all__ = ["execute_trading_account_reset"]
