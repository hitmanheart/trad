"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_task_registry.py
文件名：scheduler_task_registry.py
主要职责：为 DataUpdateScheduler 提供 task_type -> handler 的注册表 owner，
在不改变现有 handler 语义的前提下，收口 scheduler_core_mixin 中的映射构建逻辑。
"""

from __future__ import annotations

import importlib
import sys
from collections.abc import Callable
from typing import cast

from .state_store import DataUpdateTask
from .task_defs import DataUpdateTaskType

TaskHandler = Callable[[DataUpdateTask, object], None]
BusinessTaskExecutor = Callable[[DataUpdateTask, str], bool]

_TRADER_PLAN_EXPORT_IMPORT_MODULES = (
    "zservices.jobs.data_update_scheduler.context_utils",
    "zservices.trading.trading_plan_generation_shared",
    "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_generate",
    "zservices.trading.trading_plan_generation_service",
    "zservices.jobs.data_update_scheduler.scheduler_trader_plan_export",
)
_TRADER_PLAN_EXPORT_STALE_IMPORT_SYMBOLS = (
    "CompletedTaskLike",
    "exec_diag_from_result",
    "trading_plan_from_result",
)


def _is_trader_plan_export_stale_import(
    *,
    exec_fn: BusinessTaskExecutor,
    exc: ImportError,
) -> bool:
    if getattr(exec_fn, "__name__", "") != "_execute_trader_plan_export":
        return False
    message = str(exc)
    if "cannot import name" not in message:
        return False
    return any(symbol in message for symbol in _TRADER_PLAN_EXPORT_STALE_IMPORT_SYMBOLS)


def _refresh_trader_plan_export_imports() -> None:
    importlib.invalidate_caches()
    for module_name in _TRADER_PLAN_EXPORT_IMPORT_MODULES:
        module = sys.modules.get(module_name)
        if module is None:
            importlib.import_module(module_name)
            continue
        importlib.reload(module)


class SchedulerTaskRegistry:
    """Task registry owner for DataUpdateScheduler."""

    def __init__(self, *, host: object) -> None:
        self._host = host

    def _host_handler(self, name: str) -> TaskHandler:
        return cast(TaskHandler, getattr(self._host, name))

    def _host_business_executor(self, name: str) -> BusinessTaskExecutor:
        return cast(BusinessTaskExecutor, getattr(self._host, name))

    def _make_business_handler(self, exec_fn: BusinessTaskExecutor) -> TaskHandler:
        def _handler(task: DataUpdateTask, context: object) -> None:
            trace_id = (
                getattr(context, "metadata", {}).get("trace_id")
                if hasattr(context, "metadata")
                else None
            )
            if not trace_id:
                from zinfra.base.audit import generate_trace_id

                trace_id = generate_trace_id()
            try:
                ok = exec_fn(task, trace_id)
            except ImportError as exc:
                if not _is_trader_plan_export_stale_import(exec_fn=exec_fn, exc=exc):
                    raise
                _refresh_trader_plan_export_imports()
                task.metadata["stale_import_recovery"] = {
                    "status": "retried_after_refresh",
                    "reason": "trader_plan_export_import_cache_stale",
                    "original_error": str(exc),
                }
                ok = exec_fn(task, trace_id)
            if not ok:
                raise RuntimeError(task.error_message or f"{exec_fn.__name__} 执行失败")

        return _handler

    def build_task_handlers(self) -> dict[DataUpdateTaskType, TaskHandler]:
        handlers: dict[DataUpdateTaskType, TaskHandler] = {}

        handlers[DataUpdateTaskType.STOCK_PRICE] = self._host_handler("_handle_stock_price_update")
        handlers[DataUpdateTaskType.STOCK_BASIC] = self._host_handler("_handle_stock_basic_refresh")
        handlers[DataUpdateTaskType.SHARE_CAPITAL] = self._host_handler("_handle_share_capital_update")
        handlers[DataUpdateTaskType.NEWS_DATA] = self._host_handler("_handle_news_data_update")
        handlers[DataUpdateTaskType.INDEX_DATA] = self._host_handler("_handle_index_update")
        handlers[DataUpdateTaskType.FINANCIAL_DATA] = self._host_handler("_handle_financial_data_update")
        handlers[DataUpdateTaskType.TRADING_CALENDAR] = self._host_handler("_handle_trading_calendar_update")
        handlers[DataUpdateTaskType.DAILY_BASIC] = self._host_handler("_handle_daily_basic_update")

        handlers[DataUpdateTaskType.STOCK_POOL_UPDATE] = self._make_business_handler(
            self._host_business_executor("_execute_stock_pool_update")
        )
        handlers[DataUpdateTaskType.FUNDAMENTAL_ANALYSIS] = self._make_business_handler(
            self._host_business_executor("_execute_fundamental_analysis")
        )
        handlers[DataUpdateTaskType.STOCK_SELECTION] = self._make_business_handler(
            self._host_business_executor("_execute_stock_selection")
        )
        handlers[DataUpdateTaskType.SIGNAL_GENERATION] = self._make_business_handler(
            self._host_business_executor("_execute_signal_generation")
        )
        handlers[DataUpdateTaskType.STOCK_BEHAVIOR_WEEKLY_PREPARE] = self._make_business_handler(
            self._host_business_executor("_execute_stock_behavior_weekly_prepare")
        )
        handlers[DataUpdateTaskType.LGBM_WEEKLY_TRAINING] = self._make_business_handler(
            self._host_business_executor("_execute_lgbm_weekly_training")
        )
        handlers[DataUpdateTaskType.TRADER_PLAN_EXPORT] = self._make_business_handler(
            self._host_business_executor("_execute_trader_plan_export")
        )
        handlers[DataUpdateTaskType.D1D2_EVIDENCE_CHECK] = self._make_business_handler(
            self._host_business_executor("_execute_d1d2_evidence_check")
        )
        handlers[DataUpdateTaskType.RL_TRAINING] = self._make_business_handler(
            self._host_business_executor("_execute_rl_training_task")
        )
        handlers[DataUpdateTaskType.MARKET_ENV_TRAINING] = self._make_business_handler(
            self._host_business_executor("_execute_market_env_training_task")
        )
        handlers[DataUpdateTaskType.TRAINING_SCHEDULE_RUNNER] = self._make_business_handler(
            self._host_business_executor("_execute_training_schedule_runner_task")
        )
        handlers[DataUpdateTaskType.CANDIDATE_GENERATION_GOVERNANCE] = self._make_business_handler(
            self._host_business_executor("_execute_candidate_generation_governance")
        )
        handlers[DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL] = self._make_business_handler(
            self._host_business_executor("_execute_trading_plan_offline_eval")
        )
        handlers[DataUpdateTaskType.TRADE_GATE_OFFLINE_COMPARE] = self._make_business_handler(
            self._host_business_executor("_execute_trade_gate_offline_compare")
        )
        handlers[DataUpdateTaskType.TEAM_GATE_LONG_WINDOW_COMPARE] = self._make_business_handler(
            self._host_business_executor("_execute_team_gate_long_window_compare")
        )
        handlers[DataUpdateTaskType.POSITION_SIZING_MODE_OFFLINE_COMPARE] = self._make_business_handler(
            self._host_business_executor("_execute_position_sizing_mode_offline_compare")
        )
        handlers[DataUpdateTaskType.MAX_POSITION_SIZE_OFFLINE_COMPARE] = self._make_business_handler(
            self._host_business_executor("_execute_max_position_size_offline_compare")
        )
        handlers[DataUpdateTaskType.EXIT_POLICY_OFFLINE_COMPARE] = self._make_business_handler(
            self._host_business_executor("_execute_exit_policy_offline_compare")
        )
        handlers[DataUpdateTaskType.PHASE0_OFFLINE_COMPARE] = self._make_business_handler(
            self._host_business_executor("_execute_phase0_offline_compare")
        )
        handlers[DataUpdateTaskType.TRADING_POLICY_TUNING_BATCH] = self._make_business_handler(
            self._host_business_executor("_execute_trading_policy_tuning_batch")
        )
        handlers[DataUpdateTaskType.WEEKLY_GOVERNANCE_REVIEW] = self._make_business_handler(
            self._host_business_executor("_execute_weekly_governance_review")
        )
        handlers[DataUpdateTaskType.MARKET_ENV_REGIME_SIMILARITY] = self._make_business_handler(
            self._host_business_executor("_execute_market_env_regime_similarity")
        )
        handlers[DataUpdateTaskType.TRADING_PLAN_BRIEFING] = self._make_business_handler(
            self._host_business_executor("_execute_trading_plan_briefing")
        )
        handlers[DataUpdateTaskType.REVIEW_CASE_PACK] = self._make_business_handler(
            self._host_business_executor("_execute_review_case_pack")
        )
        handlers[DataUpdateTaskType.TRADING_ACCOUNT_RESET] = self._make_business_handler(
            self._host_business_executor("_execute_trading_account_reset")
        )
        handlers[DataUpdateTaskType.TRADING_ACCOUNT_CASH_EVENT] = self._make_business_handler(
            self._host_business_executor("_execute_trading_account_cash_event")
        )

        return handlers


__all__ = ["SchedulerTaskRegistry"]
