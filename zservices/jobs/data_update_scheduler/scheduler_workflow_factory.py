"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_workflow_factory.py
文件名：scheduler_workflow_factory.py
主要职责：为 DataUpdateScheduler 提供 workflow 编排 owner，
在不改变对外入口的前提下，收口 daily/weekly/training workflow 的 DAG 组装与依赖判断。
"""

from __future__ import annotations

import datetime
import json
from collections.abc import Mapping
from pathlib import Path
from threading import Lock
from typing import Protocol

from share.contracts.model_version_contracts import (
    RL_RETIRED_NONCAUSAL_REWARD_PACK_IDS,
    STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK,
    get_formal_rl_observation_schema_version,
)
from share.types import TaskStatus
from zinfra.logging import get_logger
from zinfra.utils.process_lock import ProcessLock, ProcessLockBusy, acquire_process_lock

from .state_store import DataUpdateTask
from .task_defs import DataUpdateTaskType, TaskPriority

logger = get_logger(__name__)
JsonDict = dict[str, object]

SCHEDULER_WORKFLOW_DATE_PARSE_EXCEPTIONS = (TypeError, ValueError)
SCHEDULER_TRAINING_SCHEDULE_EXCEPTIONS = (
    OSError,
    json.JSONDecodeError,
    TypeError,
    ValueError,
    AttributeError,
    RuntimeError,
)
_DAILY_WORKFLOW_TASK_TYPES = frozenset(
    {
        DataUpdateTaskType.STOCK_PRICE,
        DataUpdateTaskType.MARKET_ENV_TRAINING,
        DataUpdateTaskType.MARKET_ENV_REGIME_SIMILARITY,
        DataUpdateTaskType.STOCK_POOL_UPDATE,
        DataUpdateTaskType.STOCK_SELECTION,
        DataUpdateTaskType.TRADER_PLAN_EXPORT,
        DataUpdateTaskType.TRADING_PLAN_BRIEFING,
        DataUpdateTaskType.D1D2_EVIDENCE_CHECK,
        DataUpdateTaskType.SIGNAL_GENERATION,
    }
)
_DAILY_WORKFLOW_TASK_TYPE_VALUES = frozenset(item.value for item in _DAILY_WORKFLOW_TASK_TYPES)


class DailyWorkflowResumeHistoryInvalid(ValueError):
    """A persisted task cannot establish the original workflow frontier."""


def _restore_completed_workflow_tasks(
    *,
    collection: DataUpdateTask,
    children: list[DataUpdateTask],
    history: Mapping[str, JsonDict],
    as_of_date: str,
) -> dict[str, DataUpdateTask]:
    from zservices.preflight.local_data_coverage_service import resolve_effective_as_of_date_from_snapshot_paths

    completed = {collection.task_id: collection}
    for task in children:
        payload = history.get(task.task_id)
        if payload is None:
            continue
        md = payload.get("metadata")
        if (
            not isinstance(md, dict)
            or payload.get("task_id") != task.task_id
            or payload.get("task_type") != task.task_type.value
            or payload.get("depends_on") != task.depends_on
            or payload.get("dependent_tasks") != task.dependent_tasks
            or payload.get("status") != TaskStatus.COMPLETED.value
            or payload.get("error_message")
            or md.get("workflow_id") != task.metadata["workflow_id"]
            or ("as_of_date" in task.metadata and md.get("as_of_date") != as_of_date)
            or not all(dep in completed for dep in task.depends_on)
        ):
            raise DailyWorkflowResumeHistoryInvalid(task.task_id)
        if task.task_type == DataUpdateTaskType.STOCK_SELECTION:
            paths = md.get("stock_selection_snapshot_paths")
            history_path = paths.get("runtime_history") if isinstance(paths, dict) else None
            if not isinstance(history_path, str) or md.get("as_of_date_effective") != as_of_date:
                raise DailyWorkflowResumeHistoryInvalid(task.task_id)
            day, _ = resolve_effective_as_of_date_from_snapshot_paths(snapshot_paths={"runtime_history": history_path})
            if day != as_of_date:
                raise DailyWorkflowResumeHistoryInvalid(task.task_id)
            md = {**md, "stock_selection_snapshot_paths": {"runtime_history": history_path}}
        task.metadata = dict(md)
        task.status = TaskStatus.COMPLETED
        completed[task.task_id] = task
    if not history.keys() <= completed.keys():
        raise DailyWorkflowResumeHistoryInvalid("unexpected_workflow_history")
    return completed


class _WorkflowFactoryHost(Protocol):
    lock: Lock
    pending_workflow_tasks: dict[str, DataUpdateTask]
    completed_tasks: dict[str, DataUpdateTask]
    running_tasks: dict[str, DataUpdateTask]
    task_queues: dict[TaskPriority, list[DataUpdateTask]]

    def queue_task(self, task: DataUpdateTask) -> None: ...

    def _schedule_best_effort_trad_data_snapshot_sync_after_stock_price_update(
        self, *, task: DataUpdateTask, today: str,
    ) -> JsonDict: ...

    def _queue_task(self, task: DataUpdateTask) -> None: ...

    def create_task(
        self,
        task_type: DataUpdateTaskType,
        *,
        priority: TaskPriority,
        metadata: JsonDict | None = None,
        **kwargs: object,
    ) -> str: ...


class SchedulerWorkflowFactory:
    """Workflow owner for DataUpdateScheduler."""

    def __init__(self, *, host: _WorkflowFactoryHost) -> None:
        self._host = host

    def _ensure_pending_workflow_tasks(self) -> dict[str, DataUpdateTask]:
        pending = getattr(self._host, "pending_workflow_tasks", None)
        if not isinstance(pending, dict):
            pending = {}
            self._host.pending_workflow_tasks = pending
        return pending

    def _queue_task(self, task: DataUpdateTask) -> None:
        queue_task = getattr(self._host, "queue_task", None)
        if callable(queue_task):
            queue_task(task)
            return
        self._host._queue_task(task)  # noqa: SLF001 - compatibility with existing workflow factory fakes

    def _active_lgbm_weekly_workflow_id(self) -> str | None:
        """Return the existing weekly LGBM workflow that owns the formal lane."""
        task_candidates: list[object] = []
        for attr_name in ("running_tasks", "pending_workflow_tasks"):
            tasks = getattr(self._host, attr_name, None)
            if isinstance(tasks, dict):
                task_candidates.extend(tasks.values())

        task_queues = getattr(self._host, "task_queues", None)
        if isinstance(task_queues, dict):
            for queue in task_queues.values():
                if isinstance(queue, list):
                    task_candidates.extend(queue)

        for task in task_candidates:
            if not isinstance(task, DataUpdateTask):
                continue
            if task.task_type not in {
                DataUpdateTaskType.STOCK_BEHAVIOR_WEEKLY_PREPARE,
                DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
            }:
                continue
            metadata = task.metadata if isinstance(task.metadata, dict) else {}
            if str(metadata.get("schedule_job_id") or "") != "stock_selection_lgbm_weekly_workflow":
                continue
            workflow_id = str(metadata.get("workflow_id") or "").strip()
            if workflow_id:
                return workflow_id
        return None

    @staticmethod
    def _parse_workflow_date(value: object) -> datetime.date | None:
        raw = str(value or "").strip()
        if not raw:
            return None
        try:
            return datetime.date.fromisoformat(raw)
        except (TypeError, ValueError):
            pass
        if len(raw) == 8 and raw.isdigit():
            try:
                return datetime.datetime.strptime(raw, "%Y%m%d").date()
            except (TypeError, ValueError):
                return None
        return None

    @classmethod
    def _task_matches_daily_date(cls, task: object, target: datetime.date) -> str | None:
        if not isinstance(task, DataUpdateTask):
            return None
        if task.task_type not in _DAILY_WORKFLOW_TASK_TYPES:
            return None
        metadata = task.metadata if isinstance(task.metadata, dict) else {}
        task_date = cls._parse_workflow_date(
            metadata.get("as_of_date") or metadata.get("date")
        )
        workflow_id = str(metadata.get("workflow_id") or "").strip()
        return (
            workflow_id
            if workflow_id.startswith("daily_workflow_") and task_date == target
            else None
        )

    def _find_existing_daily_workflow(
        self, *, as_of_date: datetime.date, active_only: bool = False,
    ) -> str | None:
        """Find a same-day daily workflow in memory or persisted task history."""
        candidates: set[str] = set()
        task_maps = (
            ("running_tasks", "pending_workflow_tasks")
            if active_only
            else ("running_tasks", "pending_workflow_tasks", "completed_tasks")
        )
        for attr_name in task_maps:
            tasks = getattr(self._host, attr_name, None)
            if isinstance(tasks, dict):
                for task in tasks.values():
                    workflow_id = self._task_matches_daily_date(task, as_of_date)
                    if workflow_id:
                        candidates.add(workflow_id)
        queues = getattr(self._host, "task_queues", None)
        if isinstance(queues, dict):
            for queue in queues.values():
                if isinstance(queue, (str, bytes)):
                    continue
                try:
                    queued_tasks = iter(queue)
                except TypeError:
                    continue
                for task in queued_tasks:
                    workflow_id = self._task_matches_daily_date(task, as_of_date)
                    if workflow_id:
                        candidates.add(workflow_id)

        config = getattr(self._host, "config", None)
        history_dir = str(getattr(config, "history_dir", "") or "").strip()
        if history_dir and not active_only:
            history_path = Path(history_dir)
            try:
                history_files = history_path.glob("*.json") if history_path.is_dir() else ()
                for path in history_files:
                    try:
                        payload = json.loads(path.read_text(encoding="utf-8"))
                    except (OSError, TypeError, ValueError):
                        continue
                    if not isinstance(payload, dict):
                        continue
                    task_type_raw = str(payload.get("task_type") or "")
                    if task_type_raw not in _DAILY_WORKFLOW_TASK_TYPE_VALUES:
                        continue
                    metadata = payload.get("metadata")
                    if not isinstance(metadata, dict):
                        continue
                    task_date = self._parse_workflow_date(
                        metadata.get("as_of_date") or metadata.get("date")
                    )
                    workflow_id = str(metadata.get("workflow_id") or "").strip()
                    if workflow_id.startswith("daily_workflow_") and task_date == as_of_date:
                        candidates.add(workflow_id)
            except OSError:
                pass

        if not candidates:
            return None
        canonical = f"daily_workflow_{as_of_date:%Y%m%d}"
        return canonical if canonical in candidates else sorted(candidates)[0]

    def _acquire_daily_workflow_lock(self) -> ProcessLock | None:
        config = getattr(self._host, "config", None)
        history_dir = str(getattr(config, "history_dir", "") or "").strip()
        if not history_dir:
            return None
        lock_path = Path(history_dir) / "daily_workflow_creation.lock"
        try:
            return acquire_process_lock(path=str(lock_path), timeout_seconds=5.0)
        except ProcessLockBusy as exc:
            raise RuntimeError("daily_workflow_creation_busy") from exc

    def _persist_workflow_claim(self, task: DataUpdateTask) -> None:
        """Persist the root task so a second scheduler can observe the date claim."""
        persist = getattr(self._host, "persist_task_history", None)
        if callable(persist):
            persist(task)

    def create_daily_workflow(
        self,
        *,
        as_of_date: str | None = None,
        workflow_id: str | None = None,
        force: bool = False,
        completed_collection: DataUpdateTask | None = None,
        downstream_history: Mapping[str, JsonDict] | None = None,
        retry_collection: DataUpdateTask | None = None,
        retry_downstream: DataUpdateTask | None = None,
    ) -> str:
        parsed_date = self._parse_workflow_date(as_of_date) if as_of_date else datetime.date.today()
        if parsed_date is None:
            return self._create_daily_workflow_unlocked(
                as_of_date=as_of_date,
                workflow_id=workflow_id,
                force=force,
            )

        lock = self._acquire_daily_workflow_lock()
        try:
            explicit_workflow_id = str(workflow_id or "").strip()
            if (
                not force or explicit_workflow_id.endswith("_startup_recovery")
                or completed_collection is not None or retry_collection is not None
            ):
                existing = self._find_existing_daily_workflow(
                    as_of_date=parsed_date, active_only=force,
                )
                if existing:
                    logger.info(
                        "同一业务日已有 daily workflow，保持幂等并复用: as_of_date=%s workflow_id=%s",
                        parsed_date.isoformat(),
                        existing,
                    )
                    return existing
            resolved_workflow_id = explicit_workflow_id or f"daily_workflow_{parsed_date:%Y%m%d}"
            return self._create_daily_workflow_unlocked(
                as_of_date=parsed_date.isoformat(),
                workflow_id=resolved_workflow_id,
                force=force,
                completed_collection=completed_collection,
                downstream_history=downstream_history,
                retry_collection=retry_collection,
                retry_downstream=retry_downstream,
            )
        finally:
            if lock is not None:
                lock.release()

    def _create_daily_workflow_unlocked(
        self,
        *,
        as_of_date: str | None = None,
        workflow_id: str | None = None,
        force: bool = False,
        completed_collection: DataUpdateTask | None = None,
        downstream_history: Mapping[str, JsonDict] | None = None,
        retry_collection: DataUpdateTask | None = None,
        retry_downstream: DataUpdateTask | None = None,
    ) -> str:
        logger.info("=" * 60)
        logger.info("创建每日工作流DAG任务链")
        logger.info("=" * 60)

        effective_as_of_date = (
            str(as_of_date).strip()
            if isinstance(as_of_date, str) and str(as_of_date).strip()
            else datetime.date.today().isoformat()
        )
        workflow_id = (
            str(workflow_id).strip()
            if isinstance(workflow_id, str) and str(workflow_id).strip()
            else f"daily_workflow_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"
        )
        is_recovery = (
            workflow_id.endswith("_startup_recovery")
            or completed_collection is not None
            or retry_collection is not None
        )
        plan_generation_mode = "force_regenerate" if force and not is_recovery else "generate_if_missing"
        # Keep the default daily scope explicit on the workflow task. The
        # handler already uses DAILY_UPDATE_DATA_TYPES when this field is
        # absent, but retry governance needs the original scope to prove that
        # a targeted retry is safe instead of conservatively rerunning the
        # entire daily scope.
        from config.data_download_config import DAILY_UPDATE_DATA_TYPES

        daily_data_type_values = [data_type.value for data_type in DAILY_UPDATE_DATA_TYPES]

        task_data_collection = DataUpdateTask(
            task_id=f"{workflow_id}_data_collection",
            task_type=DataUpdateTaskType.STOCK_PRICE,
            priority=TaskPriority.HIGH,
            max_retries=5,
            metadata={
                "workflow_id": workflow_id,
                "step": 1,
                "step_name": "数据采集",
                "estimated_duration_minutes": 10,
                "task_timeout_seconds": 3000,
                "download_mode": "daily",
                "date": effective_as_of_date,
                "data_types": list(daily_data_type_values),
            },
            depends_on=[],
            dependent_tasks=[],
        )

        task_market_env_daily_facts = DataUpdateTask(
            task_id=f"{workflow_id}_market_env_daily_facts",
            task_type=DataUpdateTaskType.MARKET_ENV_TRAINING,
            priority=TaskPriority.HIGH,
            max_retries=2,
            metadata={
                "workflow_id": workflow_id,
                "step": 2,
                "step_name": "市场环境日级缓存刷新",
                "estimated_duration_minutes": 1,
                "facts_refresh_only": True,
                "market_env_lookback_days": 120,
                "index_universe": ["000300.SH", "000905.SH", "000001.SH", "000852.SH"],
                "as_of_date": effective_as_of_date,
                "training_chain_source": "daily_workflow_market_env_daily_facts",
            },
            depends_on=[task_data_collection.task_id],
            dependent_tasks=[],
        )

        task_market_env_regime_similarity = DataUpdateTask(
            task_id=f"{workflow_id}_market_env_regime_similarity",
            task_type=DataUpdateTaskType.MARKET_ENV_REGIME_SIMILARITY,
            priority=TaskPriority.NORMAL,
            max_retries=1,
            metadata={
                "workflow_id": workflow_id,
                "step": 21,
                "step_name": "历史相似环境检索",
                "estimated_duration_minutes": 1,
                "as_of_date": effective_as_of_date,
                "index_symbol": "000001.SH",
                "top_k": 5,
            },
            depends_on=[task_market_env_daily_facts.task_id],
            dependent_tasks=[],
        )

        task_stock_pool = DataUpdateTask(
            task_id=f"{workflow_id}_stock_pool",
            task_type=DataUpdateTaskType.STOCK_POOL_UPDATE,
            priority=TaskPriority.HIGH,
            max_retries=3,
            metadata={
                "workflow_id": workflow_id,
                "step": 3,
                "step_name": "股票池更新",
                "estimated_duration_minutes": 5,
                "min_stock_count": 2000,
            },
            depends_on=[task_market_env_daily_facts.task_id],
            dependent_tasks=[],
        )

        task_selection = DataUpdateTask(
            task_id=f"{workflow_id}_selection",
            task_type=DataUpdateTaskType.STOCK_SELECTION,
            priority=TaskPriority.NORMAL,
            max_retries=3,
            metadata={
                "workflow_id": workflow_id,
                "step": 5,
                "step_name": "智能选股",
                "estimated_duration_minutes": 5,
                "as_of_date": effective_as_of_date,
                "max_selections": STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK,
                "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                "max_selections_by_trader": {
                    "stable": STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK,
                    "trend": STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK,
                    "opportunistic": STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK,
                    "explorer": STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK,
                },
                "max_candidate_symbols": 200,
                "max_candidates_by_trader": {
                    "stable": 200,
                    "trend": 200,
                    "opportunistic": 200,
                    "explorer": 50,
                },
                "candidate_generation_buffer_multiplier_by_trader": {
                    "explorer": 2.5,
                },
            },
            depends_on=[task_stock_pool.task_id],
            dependent_tasks=[],
        )

        task_trader_plan = DataUpdateTask(
            task_id=f"{workflow_id}_trader_plan_export",
            task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
            priority=TaskPriority.LOW,
            max_retries=3,
            metadata={
                "workflow_id": workflow_id,
                "gate_version_id": "gate_v1_preview",
                "prefer_governed_output": False,
                "step": 6,
                "step_name": "Trader计划导出",
                "estimated_duration_minutes": 5,
                "as_of_date": effective_as_of_date,
                "plan_output_root": "reports/trader_plans",
                "plan_generation": {"mode": plan_generation_mode},
                "accounting_health_gate_enabled": True,
                "trade_executability_snapshot_gate_enabled": True,
                "trader_types": ["stable", "trend", "opportunistic", "explorer"],
            },
            depends_on=[task_selection.task_id],
            dependent_tasks=[],
        )

        task_trading_plan_brief = DataUpdateTask(
            task_id=f"{workflow_id}_trading_plan_briefing",
            task_type=DataUpdateTaskType.TRADING_PLAN_BRIEFING,
            priority=TaskPriority.NORMAL,
            max_retries=1,
            metadata={
                "workflow_id": workflow_id,
                "step": 61,
                "step_name": "每日交易简报",
                "estimated_duration_minutes": 1,
                "as_of_date": effective_as_of_date,
                "top_n": 3,
            },
            depends_on=[task_trader_plan.task_id],
            dependent_tasks=[],
        )

        task_d1d2_evidence_check = DataUpdateTask(
            task_id=f"{workflow_id}_d1d2_evidence_check",
            task_type=DataUpdateTaskType.D1D2_EVIDENCE_CHECK,
            priority=TaskPriority.NORMAL,
            max_retries=1,
            metadata={
                "workflow_id": workflow_id,
                "step": 7,
                "step_name": "D1/D2证据链护栏",
                "estimated_duration_minutes": 1,
                "as_of_date": effective_as_of_date,
                "plan_root": "reports/trader_plans",
            },
            depends_on=[task_trader_plan.task_id],
            dependent_tasks=[],
        )

        task_signal = DataUpdateTask(
            task_id=f"{workflow_id}_signal",
            task_type=DataUpdateTaskType.SIGNAL_GENERATION,
            priority=TaskPriority.NORMAL,
            max_retries=3,
            metadata={
                "workflow_id": workflow_id,
                "step": 8,
                "step_name": "信号导出(基于计划)",
                "estimated_duration_minutes": 5,
                "as_of_date": effective_as_of_date,
                "plan_output_root": "reports/trader_plans",
                "output_path": "runtime_data/daily_signals",
            },
            depends_on=[task_d1d2_evidence_check.task_id],
            dependent_tasks=[],
        )

        task_data_collection.dependent_tasks = [task_market_env_daily_facts.task_id]
        if retry_collection is not None and (
            completed_collection is not None
            or retry_collection.task_id != task_data_collection.task_id
            or retry_collection.task_type != task_data_collection.task_type
            or retry_collection.status != TaskStatus.PENDING
            or retry_collection.depends_on != task_data_collection.depends_on
            or retry_collection.dependent_tasks != task_data_collection.dependent_tasks
            or retry_collection.metadata.get("workflow_id") != workflow_id
            or retry_collection.metadata.get("date") != effective_as_of_date
        ):
            raise DailyWorkflowResumeHistoryInvalid(retry_collection.task_id)
        task_market_env_daily_facts.dependent_tasks = [
            task_stock_pool.task_id,
            task_market_env_regime_similarity.task_id,
        ]
        task_stock_pool.dependent_tasks = [task_selection.task_id]
        task_selection.dependent_tasks = [task_trader_plan.task_id]
        task_trader_plan.dependent_tasks = [
            task_d1d2_evidence_check.task_id,
            task_trading_plan_brief.task_id,
        ]
        task_d1d2_evidence_check.dependent_tasks = [task_signal.task_id]

        children = [
            task_market_env_daily_facts, task_market_env_regime_similarity,
            task_stock_pool, task_selection, task_trader_plan,
            task_trading_plan_brief, task_d1d2_evidence_check, task_signal,
        ]
        restored = (
            _restore_completed_workflow_tasks(
                collection=completed_collection, children=children,
                history=downstream_history or {}, as_of_date=effective_as_of_date,
            )
            if completed_collection is not None else {}
        )
        if retry_downstream is not None:
            expected = {
                task_trader_plan.task_id: task_trader_plan,
                task_market_env_daily_facts.task_id: task_market_env_daily_facts,
            }.get(retry_downstream.task_id)
            if (
                expected is None
                or retry_downstream.task_type != expected.task_type
                or retry_downstream.status != TaskStatus.PENDING
                or retry_downstream.retry_count <= 0
                or retry_downstream.metadata.get("workflow_id") != workflow_id
                or retry_downstream.metadata.get("as_of_date") != effective_as_of_date
                or retry_downstream.depends_on != expected.depends_on
                or retry_downstream.dependent_tasks != expected.dependent_tasks
                or not all(task_id in restored for task_id in expected.depends_on)
            ):
                raise DailyWorkflowResumeHistoryInvalid(retry_downstream.task_id)
            if expected is task_trader_plan:
                retry_downstream.metadata["plan_generation"] = expected.metadata["plan_generation"]
            elif retry_downstream.metadata.get("facts_refresh_only") is not True or any(
                retry_downstream.metadata.get(key) != expected.metadata[key]
                for key in ("market_env_lookback_days", "index_universe", "training_chain_source")
            ):
                raise DailyWorkflowResumeHistoryInvalid(retry_downstream.task_id)
        waiting_id = retry_downstream.task_id if retry_downstream is not None else None
        pending = self._ensure_pending_workflow_tasks()
        with self._host.lock:
            pending.update({
                task.task_id: task for task in children
                if task.task_id not in restored and task.task_id != waiting_id
            })

        if retry_collection is not None:
            # The persisted retry owns the root and its original delay. Only rebuild its children.
            return workflow_id
        if completed_collection is None:
            self._queue_task(task_data_collection)
            self._persist_workflow_claim(task_data_collection)
        else:
            from .runner import _process_dependent_tasks

            with self._host.lock:
                self._host.completed_tasks.update(restored)
                for completed_task in restored.values():
                    _process_dependent_tasks(self._host, completed_task)
                if retry_downstream is not None:
                    # The retry timer owns dispatch. Register it only after processing restored completions.
                    pending[retry_downstream.task_id] = retry_downstream
            self._host._schedule_best_effort_trad_data_snapshot_sync_after_stock_price_update(
                task=completed_collection, today=effective_as_of_date,
            )

        logger.info("每日工作流已创建: %s", workflow_id)
        logger.info("  - 任务1: 数据采集（起点）")
        logger.info("  - 任务2: 市场环境日级缓存刷新 [依赖: 数据采集]")
        logger.info("  - 任务2.1: 历史相似环境检索 [依赖: 市场环境日级缓存刷新]")
        logger.info("  - 任务3: 股票池更新 [依赖: 市场环境日级缓存刷新]")
        logger.info("  - 任务5: 智能选股 [依赖: 股票池更新]")
        logger.info("  - 任务6: Trader计划导出 [依赖: 智能选股]")
        logger.info("  - 任务6.1: 每日交易简报 [依赖: Trader计划导出]")
        logger.info("  - 任务7: D1/D2证据链护栏 [依赖: Trader计划导出]")
        logger.info("  - 任务8: 信号导出(基于计划) [依赖: D1/D2证据链护栏]")
        logger.info("=" * 60)
        return workflow_id

    def create_training_schedule_tasks(
        self,
        *,
        as_of_date: str | None = None,
        trigger_source: str = "training_schedule_runner",
        base_metadata: JsonDict | None = None,
    ) -> int:
        try:
            schedule_cfg: JsonDict = {}
            schedule_path = Path("config") / "training_schedule.json"
            if schedule_path.exists():
                raw = schedule_path.read_text(encoding="utf-8").strip()
                if raw:
                    obj = json.loads(raw)
                    schedule_cfg = obj if isinstance(obj, dict) else {}
            if not schedule_cfg:
                logger.info("训练计划为空, 本次不创建 RL_TRAINING 任务。")
                return 0

            if isinstance(as_of_date, str) and len(as_of_date.strip()) == 10:
                try:
                    as_of_day = datetime.date.fromisoformat(as_of_date.strip())
                except SCHEDULER_WORKFLOW_DATE_PARSE_EXCEPTIONS:
                    as_of_day = datetime.date.today()
            else:
                as_of_day = datetime.date.today()

            weekday = datetime.datetime.combine(as_of_day, datetime.time.min).strftime("%a").upper()
            created = 0

            for trader_type, cfg in schedule_cfg.items():
                if not isinstance(cfg, dict):
                    continue
                if not cfg.get("enabled", True):
                    continue

                frequency = str(cfg.get("frequency", "") or "").lower()
                day_of_week = str(cfg.get("day_of_week", "") or "").upper()

                if frequency == "weekly":
                    if not day_of_week or day_of_week != weekday:
                        continue
                elif frequency != "daily":
                    continue

                if "reward_shaping_config" in cfg:
                    raise ValueError("retired_noncausal_reward_shaping_config")
                optimization_pack_id = str(cfg.get("optimization_pack_id") or "").strip()
                if optimization_pack_id in RL_RETIRED_NONCAUSAL_REWARD_PACK_IDS:
                    raise ValueError(f"retired_noncausal_reward_pack:{optimization_pack_id}")

                metadata: JsonDict = dict(base_metadata or {})
                metadata["schedule_source"] = "training_schedule.json"
                metadata["training_schedule_trigger_source"] = str(
                    trigger_source or "training_schedule_runner"
                )
                metadata["schedule_weekday"] = weekday
                metadata["schedule_date"] = as_of_day.isoformat()
                for key, value in cfg.items():
                    if key in ("enabled", "frequency", "day_of_week"):
                        continue
                    metadata[str(key)] = value
                metadata["as_of_date"] = as_of_day.isoformat()

                if trader_type == "MoESelector":
                    logger.info("training_schedule_runner 已跳过退役条目: %s", trader_type)
                    continue

                metadata["trader_type"] = trader_type
                metadata.setdefault("schedule_mode", "formal")
                metadata.setdefault("training_chain_owner", "scheduler_rl_training_leaf")
                metadata.setdefault("training_chain_source", "scheduler_training_schedule_factory")
                metadata.setdefault(
                    "observation_schema_version",
                    str(
                        metadata.get("observation_schema_version")
                        or metadata.get("observation_profile")
                        or get_formal_rl_observation_schema_version(trader_type)
                    ),
                )
                self._host.create_task(
                    DataUpdateTaskType.RL_TRAINING,
                    priority=TaskPriority.NORMAL,
                    metadata=metadata,
                )
                created += 1

            logger.info(
                "训练计划执行器本次创建训练任务数: %s (日期: %s, weekday=%s)",
                created,
                as_of_day.isoformat(),
                weekday,
            )
            return int(created)
        except SCHEDULER_TRAINING_SCHEDULE_EXCEPTIONS as exc:  # pragma: no cover
            logger.error("执行训练计划时发生错误: %s", exc, exc_info=True)
            return 0

    def create_weekly_env_training_workflow(self) -> None:
        logger.info("=" * 60)
        logger.info("创建周度环境训练工作流")
        logger.info("=" * 60)

        workflow_id = f"weekly_env_training_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"
        as_of_date = datetime.date.today().isoformat()

        task_market_env = DataUpdateTask(
            task_id=f"{workflow_id}_market_env_training",
            task_type=DataUpdateTaskType.MARKET_ENV_TRAINING,
            priority=TaskPriority.NORMAL,
            max_retries=2,
            metadata={
                "workflow_id": workflow_id,
                "step": 1,
                "step_name": "MarketEnv训练",
                "estimated_duration_minutes": 5,
                "window_days": 730,
                "index_universe": ["000300.SH", "000905.SH", "000001.SH", "000852.SH"],
                "sampling_strategy": "index_only",
                "cadence_weeks": 1,
                "model_scope": "market",
                "as_of_date": as_of_date,
                "training_chain_source": "weekly_env_training_workflow",
            },
            depends_on=[],
            dependent_tasks=[],
        )

        task_sector_env = DataUpdateTask(
            task_id=f"{workflow_id}_sector_env_training",
            task_type=DataUpdateTaskType.MARKET_ENV_TRAINING,
            priority=TaskPriority.NORMAL,
            max_retries=2,
            metadata={
                "workflow_id": workflow_id,
                "step": 2,
                "step_name": "SectorEnv训练",
                "estimated_duration_minutes": 3,
                "window_days": 365,
                "cadence_weeks": 1,
                "model_scope": "sector",
                "as_of_date": as_of_date,
                "training_chain_source": "weekly_env_training_workflow",
            },
            depends_on=[task_market_env.task_id],
            dependent_tasks=[],
        )

        task_market_env.dependent_tasks = [task_sector_env.task_id]
        task_sector_env.dependent_tasks = []

        self._queue_task(task_market_env)
        pending = self._ensure_pending_workflow_tasks()
        with self._host.lock:
            pending[task_sector_env.task_id] = task_sector_env

    def create_weekly_lgbm_training_workflow(
        self,
        *,
        workflow_id: str | None = None,
        lgbm_training_metadata: Mapping[str, object] | None = None,
    ) -> str:
        active_workflow_id = self._active_lgbm_weekly_workflow_id()
        if active_workflow_id:
            logger.warning(
                "已有未终结的周度 LGBM 工作流，跳过重复创建: workflow_id=%s",
                active_workflow_id,
            )
            return active_workflow_id

        logger.info("=" * 60)
        logger.info("创建周度 LGBM 训练工作流")
        logger.info("=" * 60)

        workflow_id = str(workflow_id or "").strip() or (
            f"weekly_lgbm_training_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"
        )
        as_of_date = datetime.date.today().isoformat()
        schedule_job_id = "stock_selection_lgbm_weekly_workflow"
        requested_training_metadata = dict(lgbm_training_metadata or {})
        reusable_oos_evidence_path = str(requested_training_metadata.get("prequential_oos_evidence_path") or "").strip()
        reusable_oos_evidence_request_id = str(
            requested_training_metadata.get("prequential_oos_evidence_request_id") or ""
        ).strip()
        reusable_oos_evidence_research_run_id = str(
            requested_training_metadata.get("prequential_oos_evidence_research_run_id") or ""
        ).strip()

        task_stock_behavior = DataUpdateTask(
            task_id=f"{workflow_id}_stock_behavior_weekly_prepare",
            task_type=DataUpdateTaskType.STOCK_BEHAVIOR_WEEKLY_PREPARE,
            priority=TaskPriority.NORMAL,
            max_retries=1,
            metadata={
                "workflow_id": workflow_id,
                "schedule_job_id": schedule_job_id,
                "step": 1,
                "step_name": "周训前股性补缺",
                "estimated_duration_minutes": 8,
                "lookback_trading_days": 14,
                "as_of_date": as_of_date,
                "training_chain_source": "stock_selection_lgbm_weekly_workflow",
            },
            depends_on=[],
            dependent_tasks=[],
        )

        task_lgbm_training = DataUpdateTask(
            task_id=f"{workflow_id}_lgbm_weekly_training",
            task_type=DataUpdateTaskType.LGBM_WEEKLY_TRAINING,
            priority=TaskPriority.NORMAL,
            max_retries=1,
            metadata={
                "workflow_id": workflow_id,
                "schedule_job_id": schedule_job_id,
                "step": 2,
                "step_name": "正式 LGBM 周训",
                # Four paired OOS folds rebuild feature windows for candidate and
                # incumbent before the final deployment fit. This is intentionally
                # longer than the scheduler default and must not be falsely closed
                # while a worker can still reach promotion code.
                "estimated_duration_minutes": 1440,
                "task_timeout_seconds": 86400,
                "as_of_date": as_of_date,
                "training_chain_source": "stock_selection_lgbm_weekly_workflow",
                "risk_adjusted_label": True,
                "industry_neutral_label": True,
                # The workflow accepts only a completed OOS receipt path. Recipe
                # overrides are intentionally not propagated from task requests.
                **(
                    {"prequential_oos_evidence_path": reusable_oos_evidence_path}
                    | (
                        {
                            "prequential_oos_evidence_request_id": reusable_oos_evidence_request_id,
                            "prequential_oos_evidence_research_run_id": reusable_oos_evidence_research_run_id,
                        }
                        if reusable_oos_evidence_request_id and reusable_oos_evidence_research_run_id
                        else {}
                    )
                    if reusable_oos_evidence_path
                    else {}
                ),
            },
            depends_on=[task_stock_behavior.task_id],
            dependent_tasks=[],
        )

        task_stock_behavior.dependent_tasks = [task_lgbm_training.task_id]

        self._queue_task(task_stock_behavior)
        pending = self._ensure_pending_workflow_tasks()
        with self._host.lock:
            pending[task_lgbm_training.task_id] = task_lgbm_training

        logger.info("周度 LGBM 训练工作流已创建: %s", workflow_id)
        logger.info("  - 任务1: 周训前股性补缺（起点）")
        logger.info("  - 任务2: 正式 LGBM 周训 [依赖: 周训前股性补缺]")
        return workflow_id

    def trigger_dependent_tasks(self, completed_task: DataUpdateTask) -> None:
        if not completed_task.dependent_tasks:
            logger.debug("任务 %s 无下游依赖任务", completed_task.task_id)
            return

        if completed_task.status != TaskStatus.COMPLETED:
            logger.warning(
                "任务 %s 未成功完成（状态: %s），下游任务将不会触发",
                completed_task.task_id,
                completed_task.status,
            )
            return

        pending = self._ensure_pending_workflow_tasks()
        with self._host.lock:
            for dependent_task_id in completed_task.dependent_tasks:
                if dependent_task_id in pending:
                    dependent_task = pending[dependent_task_id]
                    all_deps_completed = all(
                        self.is_task_completed(dep_id) for dep_id in dependent_task.depends_on
                    )
                    if all_deps_completed:
                        step_name = dependent_task.metadata.get(
                            "step_name", dependent_task.task_type.value
                        )
                        logger.info("✅ 触发下游任务: %s (所有依赖已完成)", step_name)
                    else:
                        logger.debug("下游任务 %s 仍有未完成的依赖，暂不触发", dependent_task_id)
                else:
                    logger.warning("下游任务 %s 未在待触发队列中", dependent_task_id)

    def is_task_completed(self, task_id: str) -> bool:
        host = self._host
        if task_id in host.completed_tasks:
            return host.completed_tasks[task_id].status == TaskStatus.COMPLETED
        if task_id in host.running_tasks:
            return False
        for queue in host.task_queues.values():
            for task in queue:
                if task.task_id == task_id:
                    return False
        return False


__all__ = ["SchedulerWorkflowFactory"]
