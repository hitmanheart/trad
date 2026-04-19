"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_trading_account_reset.py
文件名：scheduler_trading_account_reset.py
文件职责：DataUpdateScheduler 的纸面账户完整重置任务执行入口；复用 accounting 重置服务与 TRADER_PLAN_EXPORT 正式导出链。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .state_store import DataUpdateTask
from .task_defs import DataUpdateTaskType, TaskPriority


def _resolve_snapshot_path(as_of_date: str) -> str:
    exact = Path("runtime_data") / "stock_selection_history" / f"{as_of_date}_stock_selection_by_trader.json"
    if exact.exists():
        return exact.as_posix()
    snapshot_dir = Path("runtime_data") / "stock_selection_history"
    if not snapshot_dir.exists():
        return ""
    candidates = sorted(snapshot_dir.glob("*_stock_selection_by_trader.json"))
    return candidates[-1].as_posix() if candidates else ""


def execute_trading_account_reset(scheduler: Any, task: DataUpdateTask, trace_id: str) -> bool:
    logger = scheduler.logger
    try:
        from zservices.accounting.trading_account_reset_service import (
            execute_trading_account_reset as _execute_reset,
        )

        metadata = task.metadata if isinstance(task.metadata, dict) else {}
        reset_at = str(metadata.get("reset_at") or "").strip()
        initial_capital = float(metadata.get("initial_capital") or 100000.0)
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

        snapshot_path = _resolve_snapshot_path(str(reset_at))
        export_task = DataUpdateTask(
            task_id=f"{task.task_id}_initial_trader_plan_export",
            task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
            priority=TaskPriority.HIGH,
            max_retries=1,
            metadata={
                "workflow_id": f"{task.task_id}_initial_export",
                "as_of_date": str(reset_at),
                "gate_version_id": "gate_v1_preview",
                "prefer_governed_output": False,
                "trade_executability_snapshot_gate_enabled": True,
                "plan_output_root": "reports/trader_plans",
                "plan_generation": {"mode": "force_regenerate"},
                "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                "account_config": account_config,
                "request_id": request_id,
                "request_source": str(metadata.get("request_source") or ""),
                "trading_account_reset_initial_export": True,
            },
        )
        if snapshot_path:
            export_task.metadata["stock_selection_snapshot_paths"] = {"runtime_history": snapshot_path}

        if not bool(scheduler._execute_trader_plan_export(export_task, trace_id)):
            task.metadata["trading_account_reset_initial_export"] = {
                "status": "error",
                "error": str(export_task.error_message or "trader_plan_export_failed"),
            }
            raise RuntimeError(str(export_task.error_message or "trader_plan_export_failed"))

        plan_root = Path("reports") / "trader_plans"
        plan_dirs = sorted([p.name for p in plan_root.iterdir() if p.is_dir()]) if plan_root.exists() else []
        task.metadata["trading_account_reset_initial_export"] = {
            "status": "ok",
            "as_of_date": str(reset_at),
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
