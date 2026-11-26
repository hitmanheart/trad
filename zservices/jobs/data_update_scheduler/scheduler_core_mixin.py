"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_core_mixin.py
文件名：scheduler_core_mixin.py
主要职责：DataUpdateScheduler 的拆分实现（从 scheduler.py 超大文件拆分，保持语义不变）。
补充说明：数据更新调度器实现，保持原日志/契约，内部逻辑拆分到子模块。
"""
import threading
import uuid
from collections.abc import Callable, Mapping
from concurrent.futures import Future
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.schedulers.base import SchedulerAlreadyRunningError
from apscheduler.triggers.cron import CronTrigger

from share.tasks.task_scheduler import BaseTaskScheduler, TaskContext
from zinfra.logging import get_logger
from zservices.governance.service_orchestrator import ServiceOrchestrator
from zservices.trading.trading_plan_generation_shared import (
    formal_team_plan_file_candidates,
    resolve_current_formal_team_plan_path,
)

from .defaults import resolve_history_dir
from .runner import TaskHandler, enqueue_task, get_runnable_tasks, start_task_execution
from .scheduler_config import DataUpdateSchedulerConfig
from .scheduler_settings_service import is_daily_scheduler_enabled
from .scheduler_task_registry import SchedulerTaskRegistry
from .scheduler_task_state_service import SchedulerTaskStateService
from .scheduler_workflow_factory import SchedulerWorkflowFactory
from .state_store import DataUpdateTask
from .task_defs import RESEARCH_IOFAST_TASK_METADATA, DataUpdateTaskType, TaskPriority

if TYPE_CHECKING:
    from .scheduler_task_state_service import _SchedulerTaskStateHost
    from .scheduler_workflow_factory import _WorkflowFactoryHost

logger = get_logger(__name__)

_FORMAL_TRADER_TYPES = ["stable", "trend", "opportunistic", "explorer"]
_STARTUP_PLAN_GAP_SCAN_TRADING_DAYS = 5
_BEIJING_TZ = ZoneInfo("Asia/Shanghai")
_RECOVERABLE_READONLY_STARTUP_EXCEPTIONS = (
    AttributeError,
    ImportError,
    KeyError,
    OSError,
    RuntimeError,
    TypeError,
    ValueError,
)
SCHEDULER_APSCHEDULER_EXCEPTIONS = (
    *_RECOVERABLE_READONLY_STARTUP_EXCEPTIONS,
    SchedulerAlreadyRunningError,
)
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class _TaskStateServiceFactory(Protocol):
    def __call__(
        self,
        *,
        host: "_SchedulerTaskStateHost",
    ) -> SchedulerTaskStateService: ...


def _as_dict(value: object) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _build_distribution_t_track_pre_open_plan_dir(*, as_of_date: str) -> Path:
    return Path("reports") / "trader_plans" / str(as_of_date)


def _build_distribution_t_track_pre_open_snapshot_path(*, as_of_date: str) -> Path:
    return Path("runtime_data") / "stock_selection_history" / f"{str(as_of_date)}_stock_selection_by_trader.json"


def _resolve_distribution_t_track_pre_open_as_of_date(*, reference_date: str) -> str | None:
    requested = str(reference_date or "").strip()
    if not requested:
        return None
    plan_root = Path("reports") / "trader_plans"
    today_plan = resolve_current_formal_team_plan_path(plan_root / requested)
    return requested if today_plan is not None else None




class DataUpdateSchedulerCoreMixin:
    @staticmethod
    def _startup_gap_snapshot_path(*, as_of_date: str) -> Path:
        return Path("runtime_data") / "stock_selection_history" / f"{str(as_of_date)}_stock_selection_by_trader.json"

    @staticmethod
    def _startup_gap_plan_paths(*, as_of_date: str) -> list[Path]:
        plan_dir = Path("reports") / "trader_plans" / str(as_of_date)
        return [plan_dir / name for name in formal_team_plan_file_candidates(include_baseline=True)] + [
            plan_dir / f"trading_plan_{trader_type}.json" for trader_type in _FORMAL_TRADER_TYPES
        ]

    @staticmethod
    def _startup_gap_account_epoch_reset_day() -> str | None:
        try:
            from zservices.trading.trading_plan_offline_evaluation_service import (
                _load_account_epoch,
                _resolve_epoch_reset_day,
            )

            reset_day = _resolve_epoch_reset_day(_load_account_epoch(runtime_root=Path("runtime_data")))
            return str(reset_day).strip() if reset_day else None
        except _RECOVERABLE_READONLY_STARTUP_EXCEPTIONS:
            return None

    def _collect_recent_formal_plan_gap_days_on_startup(
        self,
        *,
        latest_common_trade_date: str,
        recent_trading_days: int = _STARTUP_PLAN_GAP_SCAN_TRADING_DAYS,
    ) -> JsonRows:
        latest_common = str(latest_common_trade_date or "").strip()
        if not latest_common:
            return []

        from zservices.trading.calendar_service import get_calendar_service

        end_day = date.fromisoformat(latest_common)
        start_day = end_day - timedelta(days=21)
        calendar = get_calendar_service()
        cal_result = calendar.get_trading_days(
            start_date=start_day.isoformat(),
            end_date=end_day.isoformat(),
        )
        trading_days = [str(item).strip() for item in (cal_result.trading_days or []) if str(item).strip()]
        if not trading_days:
            return []

        now_bj = datetime.now(tz=_BEIJING_TZ)
        today_bj = now_bj.date().isoformat()
        # Gap repair only owns completed business days. The live same-day plan
        # belongs to the unique daily workflow (or its startup recovery). If
        # repair races that workflow, it can freeze an interim empty selector
        # snapshot and force the A-track plan into quarantine again minutes later.
        # A genuinely missed day becomes eligible naturally after midnight.
        trading_days = [day for day in trading_days if day < today_bj]
        recent_days = trading_days[-max(1, int(recent_trading_days or 1)) :]

        gaps: JsonRows = []
        for day_str in recent_days:
            snapshot_path = self._startup_gap_snapshot_path(as_of_date=day_str)
            missing_snapshot = not snapshot_path.exists()
            missing_plan_paths = [
                str(path).replace("\\", "/")
                for path in self._startup_gap_plan_paths(as_of_date=day_str)
                if not path.exists()
            ]
            if not missing_snapshot and not missing_plan_paths:
                continue
            gaps.append(
                {
                    "as_of_date": str(day_str),
                    "missing_snapshot": bool(missing_snapshot),
                    "snapshot_path": str(snapshot_path).replace("\\", "/"),
                    "missing_plan_paths": missing_plan_paths,
                }
            )
        return gaps

    def _build_startup_gap_repair_result(self, *, latest_common: str) -> JsonDict:
        return {
            "status": "skipped",
            "latest_common_trade_date": latest_common,
            "scanned_recent_trading_days": int(_STARTUP_PLAN_GAP_SCAN_TRADING_DAYS),
            "account_epoch_reset_day": None,
            "gap_days": [],
            "skipped_before_account_reset": [],
            "repaired_days": [],
            "failed_days": [],
            "evidence_refresh": {},
        }

    def _filter_startup_gap_days_after_account_reset(
        self,
        *,
        gap_days: JsonRows,
        reset_day: str | None,
    ) -> tuple[JsonRows, JsonRows]:
        if not reset_day:
            return gap_days, []
        skipped_before_reset = [
            dict(gap)
            for gap in gap_days
            if str((gap or {}).get("as_of_date") or "").strip() < str(reset_day)
        ]
        effective_gap_days = [
            gap
            for gap in gap_days
            if str((gap or {}).get("as_of_date") or "").strip() >= str(reset_day)
        ]
        return effective_gap_days, skipped_before_reset

    def _repair_single_startup_plan_gap_day(
        self,
        *,
        gap: Mapping[str, object],
        failed_days: JsonRows,
        waiting_days: list[str] | None = None,
    ) -> str | None:
        as_of_date = str(gap.get("as_of_date") or "").strip()
        if not as_of_date:
            return None
        trace_id = f"startup_gap_repair_{as_of_date.replace('-', '')}_{uuid.uuid4().hex[:8]}"
        workflow_id = f"startup_gap_repair_{as_of_date.replace('-', '')}"

        snapshot_path = self._startup_gap_snapshot_path(as_of_date=as_of_date)
        snapshot_paths: dict[str, str] | None = None
        if not snapshot_path.exists():
            try:
                required_data_readiness = self._repair_required_open_day_snapshots_for_plan_gap(
                    as_of_date=as_of_date,
                    trace_id=trace_id,
                )
            except _RECOVERABLE_READONLY_STARTUP_EXCEPTIONS as exc:
                failed_days.append(
                    {
                        "as_of_date": as_of_date,
                        "stage": "required_open_day_data_readiness",
                        "error": f"repair_exception:{type(exc).__name__}:{exc}",
                    }
                )
                return None
            readiness_status = str(required_data_readiness.get("status") or "").strip()
            if readiness_status == "waiting":
                if waiting_days is not None:
                    waiting_days.append(as_of_date)
                return None
            raw_missing_keys = required_data_readiness.get("missing_required_end_day_keys")
            missing_keys = (
                sorted(str(item) for item in raw_missing_keys if str(item).strip())
                if isinstance(raw_missing_keys, list)
                else []
            )
            if readiness_status != "success" or missing_keys:
                failed_days.append(
                    {
                        "as_of_date": as_of_date,
                        "stage": "required_open_day_data_readiness",
                        "error": (
                            f"status={readiness_status or 'unknown'};"
                            f" missing_required_end_day_keys={missing_keys}"
                        ),
                    }
                )
                return None
            market_env_task = DataUpdateTask(
                task_id=f"{workflow_id}_market_env_daily_facts_{uuid.uuid4().hex[:6]}",
                task_type=DataUpdateTaskType.MARKET_ENV_TRAINING,
                priority=TaskPriority.HIGH,
                max_retries=1,
                metadata={
                    "workflow_id": workflow_id,
                    "as_of_date": as_of_date,
                    "facts_refresh_only": True,
                    "market_env_lookback_days": 120,
                    "index_universe": ["000300.SH", "000905.SH", "000001.SH", "000852.SH"],
                    "training_chain_source": "startup_gap_repair_market_env_daily_facts",
                },
            )
            if not bool(self._execute_market_env_training_task(market_env_task, trace_id)):
                failed_days.append(
                    {
                        "as_of_date": as_of_date,
                        "stage": "market_env_daily_facts_readiness",
                        "error": str(
                            market_env_task.error_message
                            or "market_env_daily_facts_not_ready"
                        ),
                    }
                )
                return None
            from zservices.data.stock_behavior_runtime import ensure_stock_behavior_ready

            stock_behavior_readiness = ensure_stock_behavior_ready(
                required_end_date=as_of_date,
                allow_refresh=True,
                refresh_reason="startup_gap_repair",
            )
            if not bool(stock_behavior_readiness.get("success")):
                failed_days.append(
                    {
                        "as_of_date": as_of_date,
                        "stage": "stock_behavior_readiness",
                        "error": str(
                            stock_behavior_readiness.get("status")
                            or "stock_behavior_not_ready"
                        ),
                    }
                )
                return None
            selection_task = DataUpdateTask(
                task_id=f"{workflow_id}_stock_selection_{uuid.uuid4().hex[:6]}",
                task_type=DataUpdateTaskType.STOCK_SELECTION,
                priority=TaskPriority.NORMAL,
                max_retries=1,
                metadata={
                    "workflow_id": workflow_id,
                    "as_of_date": as_of_date,
                    "max_selections": 20,
                    "trader_types": list(_FORMAL_TRADER_TYPES),
                    "max_selections_by_trader": {trader_type: 20 for trader_type in _FORMAL_TRADER_TYPES},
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
                    "startup_gap_repair": True,
                    "startup_gap_repair_reason": "scheduler_startup_recent_plan_gap",
                    "stock_behavior_readiness": dict(stock_behavior_readiness),
                },
            )
            if not bool(self._execute_stock_selection(selection_task, trace_id)):
                failed_days.append(
                    {
                        "as_of_date": as_of_date,
                        "stage": "stock_selection",
                        "error": str(selection_task.error_message or "stock_selection_failed"),
                    }
                )
                return None
            raw_paths = selection_task.metadata.get("stock_selection_snapshot_paths")
            snapshot_paths = dict(raw_paths) if isinstance(raw_paths, dict) else None

        if snapshot_paths is None and snapshot_path.exists():
            snapshot_paths = {"runtime_history": str(snapshot_path).replace("\\", "/")}

        export_task = DataUpdateTask(
            task_id=f"{workflow_id}_trader_plan_export_{uuid.uuid4().hex[:6]}",
            task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
            priority=TaskPriority.NORMAL,
            max_retries=1,
            metadata={
                "workflow_id": workflow_id,
                "gate_version_id": "gate_v1_preview",
                "prefer_governed_output": False,
                "accounting_health_gate_enabled": True,
                "trade_executability_snapshot_gate_enabled": True,
                "as_of_date": as_of_date,
                "plan_output_root": "reports/trader_plans",
                "plan_generation": {"mode": "generate_if_missing"},
                "trader_types": list(_FORMAL_TRADER_TYPES),
                "stock_selection_snapshot_paths": dict(snapshot_paths or {}),
                "startup_gap_repair": True,
                "startup_gap_repair_reason": "scheduler_startup_recent_plan_gap",
            },
        )
        if not bool(self._execute_trader_plan_export(export_task, trace_id)):
            failed_days.append(
                {
                    "as_of_date": as_of_date,
                    "stage": "trader_plan_export",
                    "error": str(export_task.error_message or "trader_plan_export_failed"),
                }
            )
            return None
        missing_plan_paths = [
            path.as_posix() for path in self._startup_gap_plan_paths(as_of_date=as_of_date) if not path.is_file()
        ]
        if missing_plan_paths:
            failed_days.append(
                {
                    "as_of_date": as_of_date,
                    "stage": "trader_plan_export",
                    "error": "startup_gap_plan_files_still_missing",
                    "missing_plan_paths": missing_plan_paths,
                }
            )
            return None
        return as_of_date

    def _repair_required_open_day_snapshots_for_plan_gap(
        self,
        *,
        as_of_date: str,
        trace_id: str,
    ) -> JsonDict:
        from zservices.data.data_download_web_service import get_web_service

        with self.lock:
            worker = self._stock_price_worker
            if worker is not None and not worker.done():
                return {"status": "waiting"}
            # The cron runs outside the queue. Reserve its existing slot while
            # the direct download call is in progress.
            repair_worker: Future[object] = Future()
            self._stock_price_worker = repair_worker
        try:
            service = get_web_service()
            return _as_dict(
                service.repair_recent_required_open_day_snapshot_gaps(
                    end_date=str(as_of_date),
                    lookback_years=0.2,
                    max_repair_days=3,
                    force=False,
                    trace_id=str(trace_id),
                    write_alerts=True,
                )
            )
        finally:
            repair_worker.set_result(None)

    def _refresh_startup_gap_repair_evidence(self, *, latest_repaired_day: str) -> JsonDict:
        from zservices.preflight.trading_plan_briefing_service import generate_trading_plan_briefing_report

        evidence_refresh: JsonDict = {}
        try:
            generate_trading_plan_briefing_report(as_of_date=latest_repaired_day, write=True)
            evidence_refresh["trading_plan_briefing"] = {
                "status": "ok",
                "as_of_date": latest_repaired_day,
                "path": "runtime_data/trading_plan_brief_last.json",
            }
        except _RECOVERABLE_READONLY_STARTUP_EXCEPTIONS as exc:
            evidence_refresh["trading_plan_briefing"] = {"status": "error", "error": str(exc)}

        return evidence_refresh

    def _repair_recent_trading_plan_chain_gaps_on_startup(
        self,
        *,
        snapshot_reconcile: Mapping[str, object] | None = None,
    ) -> JsonDict:
        reconcile = _as_dict(snapshot_reconcile)
        snapshot_meta = _as_dict(reconcile.get("snapshot"))
        host_meta = _as_dict(reconcile.get("host"))
        # Formal plan-gap repair consumes the live unified data tree.  The
        # mounted snapshot is intentionally frozen for research/replay and
        # can legitimately lag the host after a daily download.  Prefer the
        # host date; use the snapshot only when the host diagnostic is absent.
        has_host_diagnostic = "latest_common_trade_date" in host_meta
        date_meta = host_meta if has_host_diagnostic else snapshot_meta
        latest_common = str(date_meta.get("latest_common_trade_date") or "").strip()
        out = self._build_startup_gap_repair_result(latest_common=latest_common)
        out["latest_common_trade_date_source"] = "host" if has_host_diagnostic else "snapshot_fallback"
        if not latest_common:
            out["reason"] = "missing_latest_common_trade_date"
            return out

        gap_days = self._collect_recent_formal_plan_gap_days_on_startup(
            latest_common_trade_date=latest_common,
            recent_trading_days=_STARTUP_PLAN_GAP_SCAN_TRADING_DAYS,
        )
        reset_day = self._startup_gap_account_epoch_reset_day()
        out["account_epoch_reset_day"] = reset_day
        gap_days, skipped_before_reset = self._filter_startup_gap_days_after_account_reset(
            gap_days=gap_days,
            reset_day=reset_day,
        )
        out["skipped_before_account_reset"] = skipped_before_reset
        out["gap_days"] = gap_days
        if not gap_days:
            out["reason"] = "all_recent_gaps_before_account_reset" if skipped_before_reset else "no_recent_gaps"
            return out

        repaired_days: list[str] = []
        failed_days: JsonRows = []
        waiting_days: list[str] = []
        for gap in gap_days:
            repaired_day = self._repair_single_startup_plan_gap_day(
                gap=gap,
                failed_days=failed_days,
                waiting_days=waiting_days,
            )
            if repaired_day:
                repaired_days.append(repaired_day)
            if waiting_days:
                break
        out["repaired_days"] = repaired_days
        out["failed_days"] = failed_days

        if waiting_days:
            out["status"] = "partial_error" if failed_days else "waiting"
            out["reason"] = "stock_price_worker_busy"
        elif not repaired_days:
            out["status"] = "partial_error" if failed_days else "skipped"
            out["reason"] = "repair_failed"
        else:
            out["status"] = "ok" if not failed_days else "partial_error"
        if not repaired_days:
            return out

        latest_repaired_day = sorted(repaired_days)[-1]
        out["evidence_refresh"] = self._refresh_startup_gap_repair_evidence(
            latest_repaired_day=latest_repaired_day,
        )
        return out

    def _run_trading_plan_gap_repair_cycle(self, *, trigger_source: str) -> JsonDict:
        snapshot_reconcile: JsonDict = {}
        try:
            snapshot_reconcile = self._reconcile_trad_data_snapshot_on_startup()
        except _RECOVERABLE_READONLY_STARTUP_EXCEPTIONS as e:
            logger.error("trading_plan_gap_repair 对账失败 [source=%s]: %s", trigger_source, e)
        try:
            repair_result = self._repair_recent_trading_plan_chain_gaps_on_startup(
                snapshot_reconcile=snapshot_reconcile,
            )
        except _RECOVERABLE_READONLY_STARTUP_EXCEPTIONS as e:
            logger.error("trading_plan_gap_repair 修复阶段失败 [source=%s]: %s", trigger_source, e)
            repair_result = {
                "status": "error",
                "reason": "repair_exception",
                "error": str(e),
                "repaired_days": [],
                "failed_days": [],
            }
        raw_repaired_days = repair_result.get("repaired_days")
        repaired_days_for_log = raw_repaired_days if isinstance(raw_repaired_days, list) else []
        raw_failed_days = repair_result.get("failed_days")
        failed_days_for_log = raw_failed_days if isinstance(raw_failed_days, list) else []
        logger.info(
            "trading_plan_gap_repair 完成 [source=%s status=%s reason=%s repaired_days=%s failed_days=%s]",
            trigger_source,
            str(repair_result.get("status") or ""),
            str(repair_result.get("reason") or "-"),
            ",".join(str(x) for x in repaired_days_for_log) or "-",
            ",".join(
                str((item or {}).get("as_of_date") or "")
                for item in failed_days_for_log
                if isinstance(item, dict)
            )
            or "-",
        )
        return repair_result

    def _get_task_state_service(self) -> SchedulerTaskStateService:
        return self._task_state_service

    def _get_task_registry(self) -> SchedulerTaskRegistry:
        registry = getattr(self, "_task_registry", None)
        if registry is None:
            registry = SchedulerTaskRegistry(host=self)
            self._task_registry = registry
        return registry

    def _get_workflow_factory(self) -> SchedulerWorkflowFactory:
        factory = getattr(self, "_workflow_factory", None)
        if factory is None:
            factory = SchedulerWorkflowFactory(host=cast("_WorkflowFactoryHost", self))
            self._workflow_factory = factory
        return factory

    def _reconcile_trad_data_snapshot_on_startup(self) -> JsonDict:
        from zservices.data.trad_data_snapshot_runtime import ensure_snapshot_ready

        result = _as_dict(ensure_snapshot_ready(
            required_end_date=None,
            refresh_reason="scheduler_startup_reconcile",
            refresh_if_needed=False,
        ))
        host_meta = _as_dict(result.get("host"))
        snapshot_meta = _as_dict(result.get("snapshot"))
        logger.info(
            "trad_data 快照启动对账完成: status=%s host_common=%s snapshot_common=%s",
            str(result.get("status") or ""),
            str(host_meta.get("latest_common_trade_date") or ""),
            str(snapshot_meta.get("latest_common_trade_date") or ""),
        )
        return result

    def __init__(
        self,
        config: DataUpdateSchedulerConfig | None = None,
        *,
        market_env_judge: object | None = None,
        task_state_service_factory: _TaskStateServiceFactory = SchedulerTaskStateService,
    ) -> None:
        from share.types import TaskStatus  # 延迟导入以保持原契约

        self.TaskStatus = TaskStatus
        self.config = config or DataUpdateSchedulerConfig()
        self.market_env_judge = market_env_judge
        self._task_state_service_factory = task_state_service_factory
        if self.config.max_concurrent_tasks <= 0:
            raise ValueError("max_concurrent_tasks must be greater than 0")
        if self.config.task_timeout <= 0:
            raise ValueError("task_timeout must be greater than 0")
        if self.config.queue_check_interval <= 0:
            raise ValueError("queue_check_interval must be greater than 0")

        # 统一复用 defaults 中的解析口径，避免 UI/scheduler 对 history_dir 理解分叉。
        history_path = Path(resolve_history_dir(history_dir=self.config.history_dir))
        history_path.mkdir(parents=True, exist_ok=True)
        self.config.history_dir = str(history_path)
        self.max_concurrent_tasks = self.config.max_concurrent_tasks
        self.task_timeout = self.config.task_timeout
        self.retry_delay = getattr(self.config, "retry_delay", 60)

        self.executor = self._init_executor(self.config.max_concurrent_tasks)
        self._stock_price_worker: Future[object] | None = None
        self._formal_export_worker: Future[object] | None = None
        self.scheduler_boot_id = uuid.uuid4().hex
        self.scheduler_started_at_utc = (
            datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()
        )
        BaseTaskScheduler.__init__(
            cast(BaseTaskScheduler, self),
            max_workers=self.config.max_concurrent_tasks,
            logger=logger,
            executor=self.executor,
        )
        misfire_grace_time = max(
            1,
            int(getattr(self.config, "schedule_misfire_grace_time", 1) or 1),
        )
        self.schedule_misfire_grace_time = misfire_grace_time
        self.scheduler = BackgroundScheduler(
            job_defaults={
                # APScheduler 3.x 默认 misfire_grace_time=1 秒，容器/线程调度轻微抖动就会导致
                # cron 任务被直接判定 missed。这里显式放宽容错窗口，但保留 coalesce/max_instances
                # 的既有单次执行语义，避免重复补跑。
                "misfire_grace_time": misfire_grace_time,
                "coalesce": True,
                "max_instances": 1,
            }
        )
        self.lock = threading.Lock()
        self._task_state_service = self._task_state_service_factory(
            host=cast("_SchedulerTaskStateHost", self)
        )
        self._get_task_state_service().initialize_state()
        self._get_task_registry()
        self._get_workflow_factory()
        self.system_status = None
        # 可选的服务编排器实例：用于系统级状态聚合/服务治理。
        # 当前核心数据下载与调度路径不依赖该对象正常工作，初始化失败会被降级处理。
        self.service_orchestrator: ServiceOrchestrator | None = None
        self._task_handlers = self._build_task_handlers()
        self.task_callbacks: dict[str, list[Callable[[DataUpdateTask, object], None]]] = {
            "on_task_start": [],
            "on_task_complete": [],
            "on_task_fail": [],
            "on_emergency_event": [],
        }
        logger.info("数据更新调度器初始化完成, 最大并发任务数: %s", self.config.max_concurrent_tasks)

    if TYPE_CHECKING:
        def _handle_stock_price_update(self, task: DataUpdateTask, context: TaskContext) -> None: ...
        def _handle_share_capital_update(self, task: DataUpdateTask, context: TaskContext) -> None: ...
        def _handle_news_data_update(self, task: DataUpdateTask, context: TaskContext) -> None: ...
        def _handle_index_update(self, task: DataUpdateTask, context: TaskContext) -> None: ...
        def _handle_financial_data_update(self, task: DataUpdateTask, context: TaskContext) -> None: ...
        def _handle_trading_calendar_update(self, task: DataUpdateTask, context: TaskContext) -> None: ...
        def _handle_daily_basic_update(self, task: DataUpdateTask, context: TaskContext) -> None: ...

        def _execute_stock_pool_update(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_fundamental_analysis(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_stock_selection(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_signal_generation(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_stock_behavior_weekly_prepare(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_lgbm_weekly_training(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_trader_plan_export(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_d1d2_evidence_check(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_rl_training_task(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_rl_policy_raw_oos_recheck(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_market_env_training_task(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_candidate_generation_governance(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_trading_plan_offline_eval(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_trade_gate_offline_compare(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_position_sizing_mode_offline_compare(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_max_position_size_offline_compare(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_exit_policy_offline_compare(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_phase0_offline_compare(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_trading_policy_tuning_batch(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_weekly_governance_review(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_market_env_regime_similarity(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_trading_plan_briefing(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_review_case_pack(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_trading_account_reset(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_trading_account_cash_event(self, task: DataUpdateTask, trace_id: str) -> bool: ...

    def _init_executor(self, max_workers: int):
        from concurrent.futures import ThreadPoolExecutor

        return ThreadPoolExecutor(max_workers=max_workers)

    def _build_task_handlers(self) -> dict[DataUpdateTaskType, TaskHandler]:
        """构建任务类型到处理函数的映射。"""
        return cast(dict[DataUpdateTaskType, TaskHandler], self._get_task_registry().build_task_handlers())

    def get_task_handler(self, task_type: DataUpdateTaskType) -> TaskHandler | None:
        """返回指定任务类型的处理器，供拆分后的 runner 使用。"""
        return self._task_handlers.get(task_type)

    def initialize(self) -> None:
        try:
            self._run_trading_plan_gap_repair_cycle(trigger_source="startup")
        except _RECOVERABLE_READONLY_STARTUP_EXCEPTIONS as e:
            logger.error("scheduler 启动补洞失败: %s", e, exc_info=True)
        try:
            # 通过治理工厂获取服务编排器实例，而不是直接构造，避免脑裂。
            # 说明：调度器核心任务（数据下载、每日工作流）并不强依赖 ServiceOrchestrator；
            # 初始化失败会回退为 None，不影响调度器本身的运行，只影响后续若要使用
            # Orchestrator 做更高级的治理/观测能力。
            from zservices.governance.service_factory import resolve_service_factory
            from zservices.governance.service_orchestrator import ServiceOrchestrator

            service_factory = resolve_service_factory()
            # 说明：
            # - 不再为调度器单独构造 zinfra.config.config_manager.ConfigManager 实例；
            # - 通过 ServiceOrchestrator 内部的默认配置适配器（基于 v2 get_config）获取配置，
            #   避免在此处重复维护配置管理逻辑。
            self.service_orchestrator = ServiceOrchestrator(service_factory=service_factory)
            logger.info("服务编排器初始化成功")
        except _RECOVERABLE_READONLY_STARTUP_EXCEPTIONS as e:  # pragma: no cover - 启动路径兜底
            logger.error("服务编排器初始化失败: %s", e)
            self.service_orchestrator = None
        schedule_config = self.config.schedule_config
        logger.info("加载调度配置: %s", schedule_config)
        for job_id, cron_expr in schedule_config.items():
            try:
                trigger = CronTrigger.from_crontab(cron_expr)
                self.scheduler.add_job(
                    self._create_scheduled_task,
                    trigger=trigger,
                    id=job_id,
                    args=[job_id],
                    replace_existing=True,
                    misfire_grace_time=self.schedule_misfire_grace_time,
                    coalesce=True,
                    max_instances=1,
                )
                logger.info("调度任务添加成功: %s -> %s", job_id, cron_expr)
            except _RECOVERABLE_READONLY_STARTUP_EXCEPTIONS as e:
                logger.error("添加调度任务失败: %s -> %s, 错误: %s", job_id, cron_expr, e)
        try:
            self.scheduler.start()
            logger.info("调度器启动成功")
        except SCHEDULER_APSCHEDULER_EXCEPTIONS as e:
            logger.error("调度器启动失败: %s", e)
        threading.Thread(target=self._monitor_queues, daemon=True).start()

    def _monitor_queues(self):
        while True:
            # Cross-process request inbox (UI/CLI -> scheduler container).
            # Best-effort only: inbox processing must not break the main task queue loop.
            try:
                from .task_request_inbox import process_task_request_inbox

                _ = process_task_request_inbox(scheduler=self)
            except _RECOVERABLE_READONLY_STARTUP_EXCEPTIONS as e:
                logger.warning("处理 task_request inbox 失败（将忽略，不影响主队列）：%s", e)

            try:
                self._process_task_queues()
            except _RECOVERABLE_READONLY_STARTUP_EXCEPTIONS as e:
                logger.error("监控队列时发生错误: %s", e)
            threading.Event().wait(self.config.queue_check_interval)

    # BaseTaskScheduler 抽象方法适配：复用现有队列处理逻辑
    def _process_queues(self) -> None:  # pragma: no cover - 目前仅用于接口满足
        """兼容 BaseTaskScheduler 抽象接口。

        当前 DataUpdateScheduler 使用自定义的 `_monitor_queues` 循环，
        该方法仅作为抽象方法实现的占位，委托到 `_process_task_queues`。
        """
        self._process_task_queues()

    def _process_task_queues(self):
        with self.lock:
            previous_download = self._stock_price_worker
            previous_export = self._formal_export_worker
            # A task may be marked failed by the watchdog before its worker returns.
            tasks_to_run = get_runnable_tasks(
                self,
                stock_price_worker_busy=previous_download is not None and not previous_download.done(),
                formal_export_worker_busy=previous_export is not None and not previous_export.done(),
            )
            logger.debug("可运行任务数: %s", len(tasks_to_run))
            for task in tasks_to_run:
                worker = start_task_execution(self, task)
                if task.task_type == DataUpdateTaskType.STOCK_PRICE:
                    self._stock_price_worker = worker
                elif task.task_type == DataUpdateTaskType.TRADER_PLAN_EXPORT:
                    self._formal_export_worker = worker

    def _create_distribution_t_track_pre_open_adjustment_task(self, *, job_id: str) -> None:
        requested_as_of_date = date.today().isoformat()
        as_of_date = _resolve_distribution_t_track_pre_open_as_of_date(
            reference_date=requested_as_of_date,
        )
        if not as_of_date:
            logger.info(
                "跳过 T轨 09:00 盘前修订: 当日 formal plan 不存在 [requested_as_of_date=%s, root=%s]",
                requested_as_of_date,
                (Path("reports") / "trader_plans").as_posix(),
            )
            return
        plan_dir = _build_distribution_t_track_pre_open_plan_dir(as_of_date=as_of_date)
        formal_plan_path = resolve_current_formal_team_plan_path(plan_dir)
        if formal_plan_path is None:
            logger.info(
                "跳过 T轨 09:00 盘前修订: 当日 formal plan 不存在 [as_of_date=%s, dir=%s]",
                as_of_date,
                plan_dir.as_posix(),
            )
            return
        snapshot_path = _build_distribution_t_track_pre_open_snapshot_path(as_of_date=as_of_date)
        metadata: JsonDict = {
            "schedule_job_id": str(job_id),
            "schedule_source": "default_schedule_config",
            "as_of_date": as_of_date,
            "plan_output_root": "reports/trader_plans",
            "plan_generation": {"mode": "read_only"},
            "distribution_t_track_adjustment_enabled": True,
            "distribution_t_track_usage_boundary": "formal_active",
            "distribution_t_track_formal_active_auto_signoff_approved": True,
            "distribution_t_track_refresh_trading_plan_brief": False,
            "distribution_t_track_refresh_daily_signals": False,
        }
        if snapshot_path.exists():
            metadata["stock_selection_snapshot_paths"] = {
                "runtime_history": snapshot_path.as_posix(),
            }
        self.create_task(
            DataUpdateTaskType.TRADER_PLAN_EXPORT,
            priority=TaskPriority.LOW,
            metadata=metadata,
        )

    def _scheduled_task_type_for_job(self, job_id: str) -> DataUpdateTaskType | None:
        job_mapping = {
            "daily_basic_update": DataUpdateTaskType.DAILY_BASIC,
            "news_data_update": DataUpdateTaskType.NEWS_DATA,
            "stock_basic_refresh": DataUpdateTaskType.STOCK_BASIC,
            "weekly_redownload": DataUpdateTaskType.STOCK_PRICE,
            "weekly_sector_snapshot_update": DataUpdateTaskType.STOCK_PRICE,
            "monthly_macro_snapshot_update": DataUpdateTaskType.STOCK_PRICE,
            "market_env_training": DataUpdateTaskType.MARKET_ENV_TRAINING,
            "sector_env_training": DataUpdateTaskType.MARKET_ENV_TRAINING,
            "weekly_trading_calendar_update": DataUpdateTaskType.TRADING_CALENDAR,
            "monthly_trading_calendar_update": DataUpdateTaskType.TRADING_CALENDAR,
            "candidate_generation_governance": DataUpdateTaskType.CANDIDATE_GENERATION_GOVERNANCE,
            "trading_plan_fair25d_baseline_refresh": DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
            "trade_gate_offline_compare": DataUpdateTaskType.TRADE_GATE_OFFLINE_COMPARE,
            "position_sizing_mode_offline_compare": DataUpdateTaskType.POSITION_SIZING_MODE_OFFLINE_COMPARE,
            "max_position_size_offline_compare": DataUpdateTaskType.MAX_POSITION_SIZE_OFFLINE_COMPARE,
            "exit_policy_offline_compare": DataUpdateTaskType.EXIT_POLICY_OFFLINE_COMPARE,
            "phase0_offline_compare": DataUpdateTaskType.PHASE0_OFFLINE_COMPARE,
            "trading_policy_tuning_batch": DataUpdateTaskType.TRADING_POLICY_TUNING_BATCH,
            "weekly_governance_review": DataUpdateTaskType.WEEKLY_GOVERNANCE_REVIEW,
        }
        return job_mapping.get(job_id)

    def _create_mapped_scheduled_task(self, *, job_id: str, task_type: DataUpdateTaskType) -> None:
        if job_id == "weekly_redownload":
            self.create_task(
                task_type,
                metadata={
                    "download_mode": "weekly_redownload",
                    "weekly_lookback_trading_days": 5,
                },
            )
        elif job_id == "weekly_sector_snapshot_update":
            self.create_task(
                task_type,
                metadata={
                    "download_mode": "sector_snapshot",
                    "years": 0.01,
                    "data_types": ["ths_index", "ths_member"],
                    "schedule_job_id": str(job_id),
                },
            )
        elif job_id == "monthly_macro_snapshot_update":
            self.create_task(
                task_type,
                metadata={
                    "download_mode": "global_snapshot",
                    "years": 0.01,
                    "data_types": ["macro"],
                    "schedule_job_id": str(job_id),
                },
            )
        elif job_id == "market_env_training":
            self.create_task(
                task_type,
                metadata={
                    "window_days": 730,
                    "index_universe": [
                        "000300.SH",
                        "000905.SH",
                        "000001.SH",
                        "000852.SH",
                    ],
                    "sampling_strategy": "index_only",
                    "cadence_weeks": 2,
                    "model_scope": "market",
                },
            )
        elif job_id == "sector_env_training":
            self.create_task(
                task_type,
                metadata={
                    "window_days": 365,
                    "cadence_weeks": 2,
                    "model_scope": "sector",
                },
            )
        elif job_id == "trading_plan_fair25d_baseline_refresh":
            self.create_task(
                task_type,
                metadata={
                    **RESEARCH_IOFAST_TASK_METADATA,
                    "schedule_job_id": str(job_id),
                    "horizons": [25],
                    "max_stale_trading_days": 3,
                    "research_initial_cash": 200000.0,
                    "runtime_channel_prefix": "research_current_incumbents_policy_raw_fair25d",
                    # Full 25d current-incumbents policy RAW replay is a heavy research rebuild.
                    # The global 30-minute timeout marks it failed without cancelling
                    # the worker, so leave enough room for normal I/O contention.
                    "task_timeout_seconds": 7200,
                },
            )
        elif job_id == "weekly_governance_review":
            self.create_task(task_type, metadata={"schedule_job_id": str(job_id)})
        else:
            self.create_task(task_type)

    def _create_scheduled_task(self, job_id: str):
        logger.info("触发调度任务: %s", job_id)

        # 全局调度开关控制：如未启用每日调度，则不创建任何定时任务实例
        if not is_daily_scheduler_enabled():
            logger.info(
                "enable_daily_scheduler=False，跳过定时任务: %s",
                job_id,
            )
            return

        # 兼容旧调度入口：stock_price_update
        # 语义约束（已决策）：默认仅保留 daily_workflow 作为每日主链路；
        # stock_price_update 作为独立 cron 入口已废弃，避免与 daily_workflow 重复下载。
        #
        # 兼容策略：
        # - 若 daily_workflow 已配置（默认是），则忽略 stock_price_update（避免重复）。
        # - 若用户自定义 schedule_config 且未启用 daily_workflow，则将其降级为“仅数据采集”
        #   （创建一条 STOCK_PRICE 任务，复用与按钮一致的下载逻辑）。
        # 每日工作流入口：直接创建一条 6 步 DAG 工作流，而不是简单的单任务
        if job_id == "daily_workflow":
            self._create_daily_workflow()
            return

        if job_id == "market_env_training":
            self._create_weekly_env_training_workflow()
            return

        if job_id == "stock_selection_lgbm_weekly_workflow":
            self._create_weekly_lgbm_training_workflow()
            return

        # 训练计划执行器: 按 training_schedule.json 创建当日需要执行的 RL_TRAINING 任务
        if job_id == "training_schedule_runner":
            if str(self.config.schedule_config.get("market_env_training") or "").strip():
                logger.info("weekly_env_training_workflow 已接管 training_schedule_runner 定时入口，跳过独立 cron")
                return
            self._create_training_schedule_tasks()
            return

        if job_id == "distribution_t_track_pre_open_adjustment":
            self._create_distribution_t_track_pre_open_adjustment_task(job_id=job_id)
            return

        if job_id == "trading_plan_gap_repair":
            try:
                self._run_trading_plan_gap_repair_cycle(trigger_source="cron")
            except _RECOVERABLE_READONLY_STARTUP_EXCEPTIONS as e:
                logger.error("定时 trading_plan_gap_repair 失败: %s", e, exc_info=True)
            return

        if job_id == "sector_env_training":
            if str(self.config.schedule_config.get("market_env_training") or "").strip():
                logger.info("weekly_env_training_workflow 已接管 sector_env_training 定时入口，跳过独立 cron")
                return

        task_type = self._scheduled_task_type_for_job(job_id)
        if task_type:
            self._create_mapped_scheduled_task(job_id=job_id, task_type=task_type)
        else:
            logger.warning("未知的调度任务: %s", job_id)

    def create_task(
        self,
        task_type: DataUpdateTaskType,
        *,
        priority: TaskPriority = TaskPriority.NORMAL,
        depends_on: list[str] | None = None,
        metadata: JsonDict | None = None,
        **kwargs,
    ) -> str:
        return self._get_task_state_service().create_task(
            task_type,
            priority=priority,
            depends_on=depends_on,
            metadata=metadata,
            **kwargs,
        )

    def cancel_task(self, task_id: str) -> bool:
        return self._get_task_state_service().cancel_task(task_id)

    def get_task_status(self, task_id: str) -> JsonDict | None:
        return self._get_task_state_service().get_task_status(task_id)

    def get_task_snapshot(self, task_id: str) -> JsonDict | None:
        """向后兼容：UI/调试端更偏好 snapshot 命名。"""
        return self.get_task_status(task_id)

    def list_tasks(
        self,
        *,
        task_type: DataUpdateTaskType | None = None,
        limit: int = 50,
    ) -> JsonRows:
        """列出当前调度器已知的任务快照（排队/运行/已完成）。"""
        return self._get_task_state_service().list_tasks(task_type=task_type, limit=limit)

    def _task_to_dict(self, task: DataUpdateTask) -> JsonDict:
        return self._get_task_state_service().task_to_dict(task)

    def persist_task_history(self, task: DataUpdateTask, *, strict: bool = False) -> None:
        """持久化任务历史，供拆分后的 runner 使用。"""
        if strict:
            self._get_task_state_service().persist_task_history(task, strict=True)
        else:
            self._persist_task_history(task)

    def _persist_task_history(self, task: DataUpdateTask):
        self._get_task_state_service().persist_task_history(task)

    # 任务处理器保持原日志文案
    def add_task_callback(
        self,
        event: str,
        callback: Callable[[DataUpdateTask, object], None],
    ) -> None:
        if event in self.task_callbacks:
            self.task_callbacks[event].append(callback)
            logger.info("回调添加成功: %s", event)
        else:
            logger.warning("未知的回调事件: %s", event)

    def clear_task_history(self) -> int:
        return self._get_task_state_service().clear_task_history()

    # ===== 每日工作流相关方法（从 daily_workflow_methods 合并） =====

    def _queue_task(self, task: DataUpdateTask) -> None:
        """将任务加入调度队列（供每日工作流起点任务使用）。"""
        enqueue_task(self, task)

    def queue_task(self, task: DataUpdateTask) -> None:
        """将任务加入调度队列，供 workflow factory 使用。"""
        self._queue_task(task)

    def create_daily_workflow(
        self,
        *,
        as_of_date: str | None = None,
        workflow_id: str | None = None,
        force: bool = False,
    ) -> str:
        """创建每日工作流，供 request inbox 等外部接线复用。"""
        return self._create_daily_workflow(
            as_of_date=as_of_date,
            workflow_id=workflow_id,
            force=force,
        )

    def _create_daily_workflow(
        self,
        *,
        as_of_date: str | None = None,
        workflow_id: str | None = None,
        force: bool = False,
    ) -> str:
        """兼容壳：委托 workflow factory 创建每日工作流。"""
        return self._get_workflow_factory().create_daily_workflow(
            as_of_date=as_of_date,
            workflow_id=workflow_id,
            force=force,
        )

    def _create_training_schedule_tasks(
        self,
        *,
        as_of_date: str | None = None,
        trigger_source: str = "training_schedule_runner",
        base_metadata: JsonDict | None = None,
    ) -> int:
        """兼容壳：委托 workflow factory 创建 training schedule 任务。"""
        return self._get_workflow_factory().create_training_schedule_tasks(
            as_of_date=as_of_date,
            trigger_source=trigger_source,
            base_metadata=base_metadata,
        )

    def _create_weekly_env_training_workflow(self) -> None:
        """兼容壳：委托 workflow factory 创建 weekly env workflow。"""
        self._get_workflow_factory().create_weekly_env_training_workflow()

    def _create_weekly_lgbm_training_workflow(
        self,
        *,
        workflow_id: str | None = None,
        lgbm_training_metadata: Mapping[str, object] | None = None,
    ) -> str:
        """兼容壳：委托 workflow factory 创建 weekly lgbm workflow。"""
        return self._get_workflow_factory().create_weekly_lgbm_training_workflow(
            workflow_id=workflow_id,
            lgbm_training_metadata=lgbm_training_metadata,
        )

    def _trigger_dependent_tasks(self, completed_task: DataUpdateTask) -> None:
        """兼容壳：委托 workflow factory 判断下游触发。"""
        self._get_workflow_factory().trigger_dependent_tasks(completed_task)

    def _is_task_completed(self, task_id: str) -> bool:
        """兼容壳：委托 workflow factory 判断任务完成状态。"""
        return self._get_workflow_factory().is_task_completed(task_id)

    # ===== 业务任务执行方法 =====
