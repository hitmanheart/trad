"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_execution_mixin.py
文件名：scheduler_execution_mixin.py
主要职责：DataUpdateScheduler 的拆分实现（从 scheduler.py 超大文件拆分，保持语义不变）。
"""


"""数据更新调度器实现，保持原日志/契约，内部逻辑拆分到子模块。"""


import datetime
import json
import logging
import math
import os
import threading
import uuid
from collections import deque
from pathlib import Path
from typing import Any, TYPE_CHECKING

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from config.path_manager import get_path_manager
from share.tasks.task_scheduler import BaseTaskScheduler
from share.types import TaskStatus
from zservices.governance.service_orchestrator import ServiceOrchestrator

from .context_utils import dedup_keep_order, find_completed_task_metadata
from .defaults import (
    DEFAULT_HISTORY_DIR,
    DEFAULT_HISTORY_RETENTION_DAYS,
    DEFAULT_MAX_CONCURRENT_TASKS,
    DEFAULT_MAX_FUNDAMENTAL_SYMBOLS,
    DEFAULT_QUEUE_CHECK_INTERVAL,
    DEFAULT_RETRY_DELAY,
    DEFAULT_SCHEDULE_CONFIG,
    DEFAULT_SIGNAL_OUTPUT_DIR,
    DEFAULT_TASK_TIMEOUT,
    DEFAULT_TOP_N_SELECTIONS,
)
from .runner import enqueue_task, get_runnable_tasks, start_task_execution
from .scheduler_settings_service import is_daily_scheduler_enabled
from .state_store import DataUpdateTask
from .task_defs import _DEFAULT_TASK_PARAMS, _TASK_TYPE_PARAMS, DataUpdateTaskType, TaskPriority

logger = logging.getLogger(__name__)




class DataUpdateSchedulerSelectionMixin:
    if TYPE_CHECKING:
        completed_tasks: dict[str, Any]

        def _json_safe(self, payload: Any) -> Any: ...

        def _write_json(self, path: Path, payload: Any) -> None: ...

    def _execute_stock_selection(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行智能选股任务（入口保持不变；逻辑已拆分到 scheduler_stock_selection）。"""
        from .scheduler_stock_selection import execute_stock_selection

        return execute_stock_selection(self, task, trace_id)

    def _persist_stock_selection_snapshot(
        self,
        *,
        runtime_dir: Path,
        as_of_date: str,
        payload: dict[str, Any],
    ) -> dict[str, str]:
        """Persist selection snapshot (runtime_data + cache/runtime_data) for offline replay.

        注意：仅增加可观测性，不改变生产决策语义。
        """
        safe_payload = self._json_safe(payload)

        runtime_latest = runtime_dir / "stock_selection_by_trader.json"
        runtime_history = (
            runtime_dir / "stock_selection_history" / f"{as_of_date}_stock_selection_by_trader.json"
        )

        # cache/runtime_data 与 runtime_data 并行双写，便于容器挂载/只读场景回放兜底
        cache_runtime_dir = runtime_dir.parent / "cache" / "runtime_data"
        cache_latest = cache_runtime_dir / "stock_selection_by_trader.json"
        cache_history = (
            cache_runtime_dir
            / "stock_selection_history"
            / f"{as_of_date}_stock_selection_by_trader.json"
        )

        self._write_json(runtime_latest, safe_payload)
        self._write_json(runtime_history, safe_payload)
        self._write_json(cache_latest, safe_payload)
        self._write_json(cache_history, safe_payload)

        return {
            "runtime_latest": str(runtime_latest).replace("\\", "/"),
            "runtime_history": str(runtime_history).replace("\\", "/"),
            "cache_latest": str(cache_latest).replace("\\", "/"),
            "cache_history": str(cache_history).replace("\\", "/"),
        }

    @staticmethod
    def _dedup_keep_order(items: list[str]) -> list[str]:
        return dedup_keep_order(items)

    def _resolve_stock_selection_for_downstream_tasks(
        self,
        task: DataUpdateTask,
        *,
        expected_task_type: DataUpdateTaskType,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """在 daily_workflow 场景下，从已完成任务中回填上游 metadata。"""
        selection_meta = task.metadata.get("stock_selection", {}) or {}
        selection_by_trader = task.metadata.get("stock_selection_by_trader") or {}

        if selection_meta or selection_by_trader:
            return selection_meta, selection_by_trader

        workflow_id = task.metadata.get("workflow_id")
        if not workflow_id:
            return selection_meta, selection_by_trader

        completed_meta = find_completed_task_metadata(
            self.completed_tasks,
            workflow_id=str(workflow_id),
            task_type=expected_task_type,
        )
        if completed_meta:
            selection_meta = completed_meta.get("stock_selection", {}) or {}
            selection_by_trader = completed_meta.get("stock_selection_by_trader") or {}

        return selection_meta, selection_by_trader

    def _write_signal_files(
        self,
        df: Any,
        *,
        output_dir: str,
        filename_base: str,
        gov_grade: str | None,
        gov_cap: float | None,
    ) -> tuple[str, str | None]:
        output_path = os.path.join(output_dir, f"{filename_base}.csv")
        df.to_csv(output_path, index=False, encoding="utf-8")

        governed_output_path: str | None = None
        if gov_grade is not None and gov_cap is not None and "position_size" in df.columns:
            governed_df = df.copy()
            governed_df["position_size_governed"] = governed_df["position_size"] * gov_cap
            governed_output_path = os.path.join(output_dir, f"{filename_base}_governed.csv")
            governed_df.to_csv(governed_output_path, index=False, encoding="utf-8")
        return output_path, governed_output_path

    def _execute_signal_generation(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行交易信号生成任务。

        当前版本：
        - 使用 OpponentSignalGenerator 基于已选股票生成交易信号；
        - 将信号写入配置路径（CSV 文件）；
        - 在 metadata 中记录输出文件路径与信号数量。
        """
        try:
            import os

            from strategies.opponent_signal_generator import OpponentSignalGenerator

            logger.info(f"[{trace_id}] 开始交易信号生成任务...")

            as_of_date: str = task.metadata.get("as_of_date") or datetime.date.today().isoformat()
            selection_meta, selection_by_trader = (
                self._resolve_stock_selection_for_downstream_tasks(
                    task,
                    expected_task_type=DataUpdateTaskType.STOCK_SELECTION,
                )
            )

            # 优先使用多 Trader 的选股结果；否则回退到旧的单列表结构
            symbols_by_trader: dict[str, list[str]] = {}
            if isinstance(selection_by_trader, dict) and selection_by_trader:
                for trader_type, payload in selection_by_trader.items():
                    if not isinstance(payload, dict):
                        continue
                    symbols = payload.get("selected_symbols") or []
                    if isinstance(symbols, list) and symbols:
                        symbols_by_trader[str(trader_type)] = [str(sym) for sym in symbols]

            if symbols_by_trader:
                preferred_order = ["stable", "trend", "opportunistic", "explorer"]
                ordered_traders = [t for t in preferred_order if t in symbols_by_trader] + sorted(
                    [t for t in symbols_by_trader.keys() if t not in preferred_order]
                )
                aggregated_symbols: list[str] = []
                for tr_type in ordered_traders:
                    aggregated_symbols.extend(symbols_by_trader[tr_type])
                selected_symbols = self._dedup_keep_order(aggregated_symbols)
            else:
                selected_symbols = selection_meta.get("selected_symbols") or []

            if not selected_symbols:
                msg = "无可用选股结果，拒绝继续生成信号（生产链路必须 fail-fast）"
                logger.error(f"[{trace_id}] {msg}")
                task.error_message = "no_selected_symbols"
                task.metadata["signal_generation"] = {
                    "generated": False,
                    "reason": "no_selected_symbols",
                }
                return False

            generator = OpponentSignalGenerator()
            signals_df = generator.generate_signals(selected_symbols, analysis_date=as_of_date)

            if signals_df.empty:
                msg = "OpponentSignalGenerator 未生成任何信号（多数情况下表示依赖数据/模块失败）"
                logger.error(f"[{trace_id}] {msg}")
                task.error_message = "empty_signals"
                task.metadata["signal_generation"] = {"generated": False, "reason": "empty_signals"}
                return False

            output_dir = task.metadata.get("output_path", DEFAULT_SIGNAL_OUTPUT_DIR)
            os.makedirs(output_dir, exist_ok=True)

            workflow_id = selection_meta.get("workflow_id") or task.metadata.get("workflow_id")
            base_name = f"{workflow_id or 'daily_workflow'}_signals"

            # 生成基于健康度治理的信号文件（预览用，不影响原始信号消费路径）
            gov_grade: str | None = None
            gov_cap: float | None = None
            try:
                from zservices.monitoring.module_health_service import get_opponent_analyzer_health
                from zservices.monitoring.opponent_health_utils import (
                    build_opponent_health_recommendation,
                )

                health = get_opponent_analyzer_health()
                rec = build_opponent_health_recommendation(health)
                gov_grade = str(rec.get("grade", "NA"))
                gov_cap = float(rec.get("cap_factor", 1.0) or 1.0)
            except Exception as exc:  # pragma: no cover - 防御性兜底
                logger.warning(
                    f"[{trace_id}] 读取 Opponent 健康度治理建议失败，将只输出原始信号: {exc}",
                    exc_info=True,
                )
                gov_grade = None
                gov_cap = None

            # 1) 兼容旧路径：写入聚合信号文件（默认消费者继续读取该文件）
            output_path, governed_output_path = self._write_signal_files(
                signals_df,
                output_dir=output_dir,
                filename_base=base_name,
                gov_grade=gov_grade,
                gov_cap=gov_cap,
            )

            # 2) 新路径：按 Trader 拆分输出（让 explorer 也能进入生产信号链路）
            signal_by_trader: dict[str, Any] = {}
            if symbols_by_trader:
                for tr_type, symbols in symbols_by_trader.items():
                    if not symbols:
                        continue
                    df = generator.generate_signals(symbols, analysis_date=as_of_date)
                    if df.empty:
                        continue
                    per_path, per_governed = self._write_signal_files(
                        df,
                        output_dir=output_dir,
                        filename_base=f"{base_name}_{tr_type}",
                        gov_grade=gov_grade,
                        gov_cap=gov_cap,
                    )
                    per_meta = {
                        "generated": True,
                        "output_path": per_path,
                        "signal_count": int(len(df)),
                    }
                    if per_governed is not None:
                        per_meta["governed_output_path"] = per_governed
                    signal_by_trader[tr_type] = per_meta

            meta: dict[str, Any] = {
                "generated": True,
                "output_path": output_path,
                "signal_count": int(len(signals_df)),
            }
            if governed_output_path is not None and gov_grade is not None and gov_cap is not None:
                meta["governance"] = {
                    "grade": gov_grade,
                    "cap_factor": gov_cap,
                    "governed_output_path": governed_output_path,
                }
            if signal_by_trader:
                meta["signal_generation_by_trader"] = signal_by_trader

            task.metadata["signal_generation"] = meta

            logger.info(
                f"[{trace_id}] 交易信号生成完成: count={len(signals_df)}, path={output_path}"
            )
            return True

        except Exception as e:  # pragma: no cover
            logger.error(f"[{trace_id}] 交易信号生成任务执行失败: {e}", exc_info=True)
            task.error_message = str(e)
            return False

    def _execute_trader_plan_export(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行 Trader 计划导出任务（入口保持不变；逻辑已拆分到 scheduler_trader_plan_export）。"""
        from .scheduler_trader_plan_export import execute_trader_plan_export

        return execute_trader_plan_export(self, task, trace_id)
