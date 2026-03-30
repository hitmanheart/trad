"""
文件路径：zservices/jobs/data_update_scheduler/scheduler_core_mixin.py
文件名：scheduler_core_mixin.py
主要职责：DataUpdateScheduler 的拆分实现（从 scheduler.py 超大文件拆分，保持语义不变）。
补充说明：数据更新调度器实现，保持原日志/契约，内部逻辑拆分到子模块。
"""


import datetime
import json
import logging
import os
import threading
import uuid
from collections import deque
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from config.path_manager import get_path_manager
from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from share.tasks.task_scheduler import BaseTaskScheduler
from share.types import TaskStatus
from zservices.governance.service_orchestrator import ServiceOrchestrator

from .defaults import DEFAULT_HISTORY_DIR
from .runner import enqueue_task, get_runnable_tasks, start_task_execution
from .scheduler_config import DataUpdateSchedulerConfig
from .scheduler_settings_service import is_daily_scheduler_enabled
from .state_store import DataUpdateTask
from .task_defs import _DEFAULT_TASK_PARAMS, _TASK_TYPE_PARAMS, DataUpdateTaskType, TaskPriority

logger = logging.getLogger(__name__)




class DataUpdateSchedulerCoreMixin:
    def _reconcile_trad_data_snapshot_on_startup(self) -> dict[str, Any]:
        from zservices.data.trad_data_snapshot_runtime import ensure_snapshot_ready

        result = ensure_snapshot_ready(
            required_end_date=None,
            refresh_reason="scheduler_startup_reconcile",
        )
        logger.info(
            "trad_data 快照启动对账完成: status=%s host_common=%s snapshot_common=%s",
            str(result.get("status") or ""),
            str(((result.get("host") or {}).get("latest_common_trade_date")) or ""),
            str(((result.get("snapshot") or {}).get("latest_common_trade_date")) or ""),
        )
        return result

    def __init__(self, config: DataUpdateSchedulerConfig | None = None):
        self.logger = logger
        from share.types import TaskStatus  # 延迟导入以保持原契约

        self.TaskStatus = TaskStatus
        self.config = config or DataUpdateSchedulerConfig()
        if self.config.max_concurrent_tasks <= 0:
            raise ValueError("max_concurrent_tasks must be greater than 0")
        if self.config.task_timeout <= 0:
            raise ValueError("task_timeout must be greater than 0")
        if self.config.queue_check_interval <= 0:
            raise ValueError("queue_check_interval must be greater than 0")

        # 若使用默认 logical 历史目录，则通过 PathService 映射到统一缓存目录
        history_dir = self.config.history_dir
        try:
            if history_dir == DEFAULT_HISTORY_DIR:
                cache_root = get_path_manager().get_cache_dir("data")
                history_path = cache_root / "data_update_history"
            else:
                history_path = Path(history_dir)
        except Exception:
            history_path = Path(history_dir)

        history_path.mkdir(parents=True, exist_ok=True)
        self.config.history_dir = str(history_path)
        self.task_queues: dict[TaskPriority, deque[DataUpdateTask]] = {
            TaskPriority.EMERGENCY: deque(),
            TaskPriority.HIGH: deque(),
            TaskPriority.NORMAL: deque(),
            TaskPriority.LOW: deque(),
        }
        self.max_concurrent_tasks = self.config.max_concurrent_tasks
        self.task_timeout = self.config.task_timeout
        self.retry_delay = getattr(self.config, "retry_delay", 60)
        self.running_tasks: dict[str, DataUpdateTask] = {}
        self.completed_tasks: dict[str, DataUpdateTask] = {}
        self.pending_workflow_tasks: dict[str, DataUpdateTask] = {}

        self.executor = self._init_executor(self.config.max_concurrent_tasks)
        BaseTaskScheduler.__init__(
            cast(Any, self),
            max_workers=self.config.max_concurrent_tasks,
            logger=logger,
            executor=self.executor,
        )
        self.scheduler = BackgroundScheduler()
        self.lock = threading.Lock()
        self.system_status = None
        # 可选的服务编排器实例：用于系统级状态聚合/服务治理。
        # 当前核心数据下载与调度路径不依赖该对象正常工作，初始化失败会被降级处理。
        self.service_orchestrator: ServiceOrchestrator | None = None
        self._task_handlers = self._build_task_handlers()
        self.task_callbacks: dict[str, list] = {
            "on_task_start": [],
            "on_task_complete": [],
            "on_task_fail": [],
            "on_emergency_event": [],
        }
        logger.info(f"数据更新调度器初始化完成, 最大并发任务数: {self.config.max_concurrent_tasks}")

    if TYPE_CHECKING:
        def _handle_stock_price_update(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _handle_share_capital_update(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _handle_news_data_update(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _handle_index_update(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _handle_financial_data_update(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _handle_trading_calendar_update(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _handle_daily_basic_update(self, task: DataUpdateTask, trace_id: str) -> bool: ...

        def _execute_stock_pool_update(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_fundamental_analysis(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_opponent_analysis(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_stock_selection(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_signal_generation(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_stock_behavior_weekly_prepare(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_lgbm_weekly_training(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_trader_plan_export(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_d1d2_evidence_check(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_rl_training_task(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_market_env_training_task(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_moe_training_task(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_moe_canary_governance(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_candidate_generation_governance(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_trading_plan_offline_eval(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_trade_gate_offline_compare(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_team_gate_long_window_compare(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_position_sizing_mode_offline_compare(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_exit_policy_offline_compare(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_phase0_offline_compare(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_trading_policy_tuning_batch(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_weekly_governance_review(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_market_env_regime_similarity(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_trading_plan_briefing(self, task: DataUpdateTask, trace_id: str) -> bool: ...
        def _execute_review_case_pack(self, task: DataUpdateTask, trace_id: str) -> bool: ...

    def _init_executor(self, max_workers: int):
        from concurrent.futures import ThreadPoolExecutor

        return ThreadPoolExecutor(max_workers=max_workers)

    def _build_task_handlers(self) -> dict[DataUpdateTaskType, Any]:
        """构建任务类型到处理函数的映射。

        数据更新类任务直接映射到 `_handle_*_update`，业务类每日工作流任务
        通过适配层调用 `_execute_*` 系列方法。
        """

        handlers: dict[DataUpdateTaskType, Any] = {}

        # 数据采集/更新任务
        handlers[DataUpdateTaskType.STOCK_PRICE] = self._handle_stock_price_update
        handlers[DataUpdateTaskType.STOCK_BASIC] = self._handle_stock_basic_refresh
        # 保留 SHARE_CAPITAL handler 以兼容可能的手工/脚本触发，但默认调度已不再创建
        # 对应的 share_capital_update 定时任务，由统一下载主线维护股本数据。
        handlers[DataUpdateTaskType.SHARE_CAPITAL] = self._handle_share_capital_update
        handlers[DataUpdateTaskType.NEWS_DATA] = self._handle_news_data_update
        handlers[DataUpdateTaskType.INDEX_DATA] = self._handle_index_update
        handlers[DataUpdateTaskType.FINANCIAL_DATA] = self._handle_financial_data_update
        handlers[DataUpdateTaskType.TRADING_CALENDAR] = self._handle_trading_calendar_update
        handlers[DataUpdateTaskType.DAILY_BASIC] = self._handle_daily_basic_update

        # 每日工作流业务任务：通过统一适配器调用 `_execute_*` 方法
        def _make_business_handler(exec_fn):
            def _handler(task: DataUpdateTask, context: Any) -> None:
                # trace_id 优先来自任务上下文的 metadata，其次自动生成
                trace_id = (
                    getattr(context, "metadata", {}).get("trace_id")
                    if hasattr(context, "metadata")
                    else None
                )
                if not trace_id:
                    from zinfra.base.audit import generate_trace_id

                    trace_id = generate_trace_id()
                ok = exec_fn(task, trace_id)
                if not ok:
                    # 由调度器的异常处理逻辑标记任务失败并触发重试
                    raise RuntimeError(task.error_message or f"{exec_fn.__name__} 执行失败")

            return _handler

        handlers[DataUpdateTaskType.STOCK_POOL_UPDATE] = _make_business_handler(
            self._execute_stock_pool_update
        )
        handlers[DataUpdateTaskType.FUNDAMENTAL_ANALYSIS] = _make_business_handler(
            self._execute_fundamental_analysis
        )
        handlers[DataUpdateTaskType.OPPONENT_ANALYSIS] = _make_business_handler(
            self._execute_opponent_analysis
        )
        handlers[DataUpdateTaskType.STOCK_SELECTION] = _make_business_handler(
            self._execute_stock_selection
        )
        handlers[DataUpdateTaskType.SIGNAL_GENERATION] = _make_business_handler(
            self._execute_signal_generation
        )
        handlers[DataUpdateTaskType.STOCK_BEHAVIOR_WEEKLY_PREPARE] = _make_business_handler(
            self._execute_stock_behavior_weekly_prepare
        )
        handlers[DataUpdateTaskType.LGBM_WEEKLY_TRAINING] = _make_business_handler(
            self._execute_lgbm_weekly_training
        )
        # Trader 计划导出任务: 调用统一计划生成入口并输出汇总报表
        handlers[DataUpdateTaskType.TRADER_PLAN_EXPORT] = _make_business_handler(
            self._execute_trader_plan_export
        )
        # D1/D2 证据链护栏（facts-only）：验证关键口径对齐后再进入下游（避免污染 SSOT）
        handlers[DataUpdateTaskType.D1D2_EVIDENCE_CHECK] = _make_business_handler(
            self._execute_d1d2_evidence_check
        )
        # RL 训练任务: 通过统一调度入口触发 Trader 内 RL 训练
        handlers[DataUpdateTaskType.RL_TRAINING] = _make_business_handler(
            self._execute_rl_training_task
        )
        # MarketEnv 模型训练任务: 触发 MarketEnv 环境模型离线训练
        handlers[DataUpdateTaskType.MARKET_ENV_TRAINING] = _make_business_handler(
            self._execute_market_env_training_task
        )
        handlers[DataUpdateTaskType.TRAINING_SCHEDULE_RUNNER] = _make_business_handler(
            self._execute_training_schedule_runner_task
        )
        # MoE 选股器训练任务: 触发 MoE 训练运行时
        handlers[DataUpdateTaskType.MOE_TRAINING] = _make_business_handler(
            self._execute_moe_training_task
        )
        # MoE Canary 治理任务: 周期性执行门禁评估（必要时自动回滚）
        handlers[DataUpdateTaskType.MOE_CANARY_GOVERNANCE] = _make_business_handler(
            self._execute_moe_canary_governance
        )
        # CandidateGeneration 治理任务: 评估 shadow challenger 并自动晋升
        handlers[DataUpdateTaskType.CANDIDATE_GENERATION_GOVERNANCE] = _make_business_handler(
            self._execute_candidate_generation_governance
        )
        # TradingPlan 离线评估证据任务: A/B 基线对照（不改变交易行为）
        handlers[DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL] = _make_business_handler(
            self._execute_trading_plan_offline_eval
        )
        # TradeGate 离线对照证据任务: 生成上一个自然月的多线路对照报告（不改变交易行为）
        handlers[DataUpdateTaskType.TRADE_GATE_OFFLINE_COMPARE] = _make_business_handler(
            self._execute_trade_gate_offline_compare
        )
        # Team Gate 长窗 apply/off 对照证据任务：研究/重大决策入口（sandbox-only）
        handlers[DataUpdateTaskType.TEAM_GATE_LONG_WINDOW_COMPARE] = _make_business_handler(
            self._execute_team_gate_long_window_compare
        )
        handlers[DataUpdateTaskType.POSITION_SIZING_MODE_OFFLINE_COMPARE] = _make_business_handler(
            self._execute_position_sizing_mode_offline_compare
        )
        handlers[DataUpdateTaskType.EXIT_POLICY_OFFLINE_COMPARE] = _make_business_handler(
            self._execute_exit_policy_offline_compare
        )
        handlers[DataUpdateTaskType.PHASE0_OFFLINE_COMPARE] = _make_business_handler(
            self._execute_phase0_offline_compare
        )
        handlers[DataUpdateTaskType.TRADING_POLICY_TUNING_BATCH] = _make_business_handler(
            self._execute_trading_policy_tuning_batch
        )
        # 周评审一键治理产物（facts-only, monitoring-only；不改变交易语义）
        handlers[DataUpdateTaskType.WEEKLY_GOVERNANCE_REVIEW] = _make_business_handler(
            self._execute_weekly_governance_review
        )
        handlers[DataUpdateTaskType.MARKET_ENV_REGIME_SIMILARITY] = _make_business_handler(
            self._execute_market_env_regime_similarity
        )
        handlers[DataUpdateTaskType.TRADING_PLAN_BRIEFING] = _make_business_handler(
            self._execute_trading_plan_briefing
        )
        handlers[DataUpdateTaskType.REVIEW_CASE_PACK] = _make_business_handler(
            self._execute_review_case_pack
        )

        return handlers

    def initialize(self):
        try:
            self._reconcile_trad_data_snapshot_on_startup()
        except Exception as e:
            logger.error(f"trad_data 快照启动对账失败: {e}")
        try:
            # 通过治理工厂获取服务编排器实例，而不是直接构造，避免脑裂。
            # 说明：调度器核心任务（数据下载、每日工作流）并不强依赖 ServiceOrchestrator；
            # 初始化失败会回退为 None，不影响调度器本身的运行，只影响后续若要使用
            # Orchestrator 做更高级的治理/观测能力。
            from zservices.governance.service_factory import get_service_factory
            from zservices.governance.service_orchestrator import ServiceOrchestrator

            service_factory = get_service_factory()
            # 说明：
            # - 不再为调度器单独构造 zinfra.config.config_manager.ConfigManager 实例；
            # - 通过 ServiceOrchestrator 内部的默认配置适配器（基于 v2 get_config）获取配置，
            #   避免在此处重复维护配置管理逻辑。
            self.service_orchestrator = ServiceOrchestrator(service_factory=service_factory)
            logger.info("服务编排器初始化成功")
        except Exception as e:  # pragma: no cover - 启动路径兜底
            logger.error(f"服务编排器初始化失败: {e}")
            self.service_orchestrator = None
        schedule_config = self.config.schedule_config
        logger.info(f"加载调度配置: {schedule_config}")
        for job_id, cron_expr in schedule_config.items():
            try:
                trigger = CronTrigger.from_crontab(cron_expr)
                self.scheduler.add_job(
                    self._create_scheduled_task,
                    trigger=trigger,
                    id=job_id,
                    args=[job_id],
                    replace_existing=True,
                )
                logger.info(f"调度任务添加成功: {job_id} -> {cron_expr}")
            except Exception as e:
                logger.error(f"添加调度任务失败: {job_id} -> {cron_expr}, 错误: {e}")
        try:
            self.scheduler.start()
            logger.info("调度器启动成功")
        except Exception as e:
            logger.error(f"调度器启动失败: {e}")
        threading.Thread(target=self._monitor_queues, daemon=True).start()

    def _monitor_queues(self):
        while True:
            # Cross-process request inbox (UI/CLI -> scheduler container).
            # Best-effort only: inbox processing must not break the main task queue loop.
            try:
                from .task_request_inbox import process_task_request_inbox

                _ = process_task_request_inbox(scheduler=self)
            except Exception as e:
                logger.warning(f"处理 task_request inbox 失败（将忽略，不影响主队列）：{e}")

            try:
                self._process_task_queues()
            except Exception as e:
                logger.error(f"监控队列时发生错误: {e}")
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
            tasks_to_run = get_runnable_tasks(self)
            logger.debug(f"可运行任务数: {len(tasks_to_run)}")
            for task in tasks_to_run:
                start_task_execution(self, task)

    def _create_scheduled_task(self, job_id: str):
        logger.info(f"触发调度任务: {job_id}")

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

        if job_id == "sector_env_training":
            if str(self.config.schedule_config.get("market_env_training") or "").strip():
                logger.info("weekly_env_training_workflow 已接管 sector_env_training 定时入口，跳过独立 cron")
                return

        job_mapping = {
            "daily_basic_update": DataUpdateTaskType.DAILY_BASIC,
            "news_data_update": DataUpdateTaskType.NEWS_DATA,
            "stock_basic_refresh": DataUpdateTaskType.STOCK_BASIC,
            "weekly_redownload": DataUpdateTaskType.STOCK_PRICE,
            # 板块（ths_index/ths_member）为 global_versioned：weekly 归档一次，降低按历史 as_of 回放时取不到 <= 快照的概率。
            "weekly_sector_snapshot_update": DataUpdateTaskType.STOCK_PRICE,
            "market_env_training": DataUpdateTaskType.MARKET_ENV_TRAINING,
            "sector_env_training": DataUpdateTaskType.MARKET_ENV_TRAINING,
            "weekly_trading_calendar_update": DataUpdateTaskType.TRADING_CALENDAR,
            "monthly_trading_calendar_update": DataUpdateTaskType.TRADING_CALENDAR,
            "candidate_generation_governance": DataUpdateTaskType.CANDIDATE_GENERATION_GOVERNANCE,
            "moe_canary_governance": DataUpdateTaskType.MOE_CANARY_GOVERNANCE,
            "trading_plan_offline_eval": DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL,
            "trade_gate_offline_compare": DataUpdateTaskType.TRADE_GATE_OFFLINE_COMPARE,
            "team_gate_long_window_compare": DataUpdateTaskType.TEAM_GATE_LONG_WINDOW_COMPARE,
            "position_sizing_mode_offline_compare": DataUpdateTaskType.POSITION_SIZING_MODE_OFFLINE_COMPARE,
            "exit_policy_offline_compare": DataUpdateTaskType.EXIT_POLICY_OFFLINE_COMPARE,
            "phase0_offline_compare": DataUpdateTaskType.PHASE0_OFFLINE_COMPARE,
            "trading_policy_tuning_batch": DataUpdateTaskType.TRADING_POLICY_TUNING_BATCH,
            "weekly_governance_review": DataUpdateTaskType.WEEKLY_GOVERNANCE_REVIEW,
        }
        task_type = job_mapping.get(job_id)
        if task_type:
            params = _TASK_TYPE_PARAMS.get(task_type, _DEFAULT_TASK_PARAMS)
            # Tag scheduled download intent so handlers can keep semantics stable.
            # - weekly_redownload: re-download last N trading days (force=True)
            if job_id == "weekly_redownload":
                self.create_task(
                    task_type,
                    metadata={
                        "download_mode": "weekly_redownload",
                        "weekly_lookback_trading_days": 5,
                    },
                    **params,
                )
            elif job_id == "weekly_sector_snapshot_update":
                # Board snapshot archival: refresh ths_index/ths_member once a week.
                # NOTE: these are global_versioned snapshots; the handler must NOT require trading-day.
                self.create_task(
                    task_type,
                    metadata={
                        "download_mode": "sector_snapshot",
                        "years": 0.01,  # small positive value; download_initial_data will only run global_versioned types
                        "data_types": ["ths_index", "ths_member"],
                        "schedule_job_id": str(job_id),
                    },
                    **params,
                )
            elif job_id == "market_env_training":
                # MarketEnv 训练：weekly 刷新（本地指数 SSOT），为 cap_factor/governed artifacts 提供证据来源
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
                    **params,
                )
            elif job_id == "sector_env_training":
                self.create_task(
                    task_type,
                    metadata={
                        "window_days": 365,
                        "cadence_weeks": 2,
                        "model_scope": "sector",
                    },
                    **params,
                )
            elif job_id == "trading_plan_offline_eval":
                # Tag scheduled tasks so downstream handlers can enforce "weekly-only auto apply"
                # without affecting UI/CLI-triggered reruns.
                self.create_task(
                    task_type,
                    metadata={"schedule_job_id": str(job_id)},
                    **params,
                )
            elif job_id == "weekly_governance_review":
                # 仅标注为 scheduled job，方便 handler 记录/审计；不影响产物语义。
                self.create_task(
                    task_type,
                    metadata={"schedule_job_id": str(job_id)},
                    **params,
                )
            else:
                self.create_task(task_type, **params)
        else:
            logger.warning(f"未知的调度任务: {job_id}")

    def create_task(
        self,
        task_type: DataUpdateTaskType,
        *,
        priority: TaskPriority = TaskPriority.NORMAL,
        depends_on: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        **kwargs,
    ) -> str:
        task_id = str(uuid.uuid4())
        task_params = _TASK_TYPE_PARAMS.get(task_type, _DEFAULT_TASK_PARAMS).copy()
        task_params.update(kwargs)
        task = DataUpdateTask(
            task_id=task_id,
            task_type=task_type,
            priority=priority,
            metadata=metadata or {},
            depends_on=depends_on or [],
        )
        with self.lock:
            enqueue_task(self, task)
            if task.depends_on:
                self.pending_workflow_tasks[task.task_id] = task
        self._persist_task_history(task)
        logger.info(f"创建任务: {task.task_id} ({task.task_type}), 优先级: {task.priority}")
        return task_id

    def cancel_task(self, task_id: str) -> bool:
        with self.lock:
            if task_id in self.running_tasks:
                del self.running_tasks[task_id]
                logger.info(f"运行任务已取消: {task_id}")
                return True
            for queue in self.task_queues.values():
                for task in list(queue):
                    if task.task_id == task_id:
                        queue.remove(task)
                        logger.info(f"排队任务已取消: {task_id}")
                        return True
        logger.warning(f"未找到需要取消的任务: {task_id}")
        return False

    def get_task_status(self, task_id: str) -> dict[str, Any] | None:
        with self.lock:
            for queue in self.task_queues.values():
                for task in queue:
                    if task.task_id == task_id:
                        return self._task_to_dict(task)
            if task_id in self.running_tasks:
                return self._task_to_dict(self.running_tasks[task_id])
            if task_id in self.completed_tasks:
                return self._task_to_dict(self.completed_tasks[task_id])
        return None

    def get_task_snapshot(self, task_id: str) -> dict[str, Any] | None:
        """向后兼容：UI/调试端更偏好 snapshot 命名。"""
        return self.get_task_status(task_id)

    def list_tasks(
        self,
        *,
        task_type: DataUpdateTaskType | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """列出当前调度器已知的任务快照（排队/运行/已完成）。"""
        limit = max(int(limit), 0)
        with self.lock:
            tasks: list[DataUpdateTask] = []
            for queue in self.task_queues.values():
                tasks.extend(list(queue))
            tasks.extend(list(self.running_tasks.values()))
            tasks.extend(list(self.completed_tasks.values()))

        if task_type is not None:
            tasks = [t for t in tasks if t.task_type == task_type]

        tasks.sort(key=lambda t: t.created_at, reverse=True)
        if limit:
            tasks = tasks[:limit]
        return [self._task_to_dict(t) for t in tasks]

    def _task_to_dict(self, task: DataUpdateTask) -> dict[str, Any]:
        return {
            "task_id": task.task_id,
            "task_type": task.task_type.value,
            "priority": task.priority.value,
            "status": task.status.value,
            "created_at": task.created_at.isoformat(),
            "started_at": task.started_at.isoformat() if task.started_at else None,
            "completed_at": task.completed_at.isoformat() if task.completed_at else None,
            "scheduled_at": task.scheduled_at.isoformat() if task.scheduled_at else None,
            "metadata": task.metadata,
            "error_message": task.error_message,
            "retry_count": task.retry_count,
            "max_retries": task.max_retries,
            "depends_on": task.depends_on,
            "dependent_tasks": task.dependent_tasks,
        }

    def _persist_task_history(self, task: DataUpdateTask):
        try:
            history_file = os.path.join(self.config.history_dir, f"{task.task_id}.json")
            with open(history_file, "w", encoding="utf-8") as f:
                json.dump(self._task_to_dict(task), f, ensure_ascii=False, indent=2)
            logger.info(f"任务历史记录已保存: {history_file}")
        except Exception as e:
            logger.error(f"保存任务历史记录失败: {e}")

    # 任务处理器保持原日志文案
    def add_task_callback(self, event: str, callback):
        if event in self.task_callbacks:
            self.task_callbacks[event].append(callback)
            logger.info(f"回调添加成功: {event}")
        else:
            logger.warning(f"未知的回调事件: {event}")

    def clear_task_history(self) -> int:
        deleted = 0
        try:
            now = datetime.datetime.now()
            for file in os.listdir(self.config.history_dir):
                file_path = os.path.join(self.config.history_dir, file)
                if os.path.isfile(file_path):
                    file_time = datetime.datetime.fromtimestamp(os.path.getmtime(file_path))
                    if (now - file_time).days > self.config.history_retention_days:
                        os.remove(file_path)
                        deleted += 1
            logger.info(f"清理历史记录完成, 删除 {deleted} 条记录")
        except Exception as e:
            logger.error(f"清理历史记录失败: {e}")
        return deleted

    # ===== 每日工作流相关方法（从 daily_workflow_methods 合并） =====

    def _queue_task(self, task: DataUpdateTask) -> None:
        """将任务加入调度队列（供每日工作流起点任务使用）。"""
        enqueue_task(self, task)

    def _create_daily_workflow(self):
        """创建每日工作流DAG任务链

        工作流：
        17:30 数据采集 → 股票池更新 → 基本面分析 →
        (对手盘验证 ⟂ 智能选股) → Trader计划导出 → D1/D2证据链护栏 → 信号导出

        特点：
        - DAG依赖链：前序任务成功后自动触发后续任务
        - 差异化重试：数据采集30分钟×5次，业务任务2分钟起步×3次
        - 失败隔离：某个任务失败不影响其他独立任务
        """

        logger.info("=" * 60)
        logger.info("创建每日工作流DAG任务链")
        logger.info("=" * 60)

        # 生成工作流ID（用于关联所有任务）
        workflow_id = f"daily_workflow_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"

        # 任务1: 数据采集（17:30）- 工作流起点
        task_data_collection = DataUpdateTask(
            task_id=f"{workflow_id}_data_collection",
            task_type=DataUpdateTaskType.STOCK_PRICE,  # 复用现有类型（调用统一更新）
            priority=TaskPriority.HIGH,
            max_retries=5,  # 数据采集任务：5次重试
              metadata={
                  "workflow_id": workflow_id,
                  "step": 1,
                  "step_name": "数据采集",
                  "estimated_duration_minutes": 10,
                  "download_mode": "daily",
              },
            depends_on=[],  # 无依赖，作为起点
            dependent_tasks=[],  # 将在下面设置
        )

        # 任务2: MarketEnv 日级事实刷新（17:35）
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
                "index_universe": ["000001.SH"],
                "as_of_date": datetime.date.today().isoformat(),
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
                "as_of_date": datetime.date.today().isoformat(),
                "index_symbol": "000001.SH",
                "top_k": 5,
            },
            depends_on=[task_market_env_daily_facts.task_id],
            dependent_tasks=[],
        )

        # 任务3: 股票池更新（17:40）
        task_stock_pool = DataUpdateTask(
            task_id=f"{workflow_id}_stock_pool",
            task_type=DataUpdateTaskType.STOCK_POOL_UPDATE,
            priority=TaskPriority.HIGH,
            max_retries=3,  # 业务任务：3次重试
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

        # 任务4: 基本面分析（17:45）
        task_fundamental = DataUpdateTask(
            task_id=f"{workflow_id}_fundamental",
            task_type=DataUpdateTaskType.FUNDAMENTAL_ANALYSIS,
            priority=TaskPriority.HIGH,
            max_retries=3,
            metadata={
                "workflow_id": workflow_id,
                "step": 4,
                "step_name": "基本面分析",
                "estimated_duration_minutes": 10,
                "trader_types": ["stable", "trend", "opportunistic"],
            },
            depends_on=[task_stock_pool.task_id],
            dependent_tasks=[],
        )

        # 任务5: 对手盘分析（17:55）⭐ 核心
        task_opponent = DataUpdateTask(
            task_id=f"{workflow_id}_opponent",
            task_type=DataUpdateTaskType.OPPONENT_ANALYSIS,
            priority=TaskPriority.HIGH,
            max_retries=3,
            metadata={
                "workflow_id": workflow_id,
                "step": 5,
                "step_name": "对手盘分析",
                "estimated_duration_minutes": 15,
                "min_confidence": 0.6,
            },
            depends_on=[task_fundamental.task_id],
            dependent_tasks=[],
        )

        # 任务6: 智能选股（18:10）
        task_selection = DataUpdateTask(
            task_id=f"{workflow_id}_selection",
            task_type=DataUpdateTaskType.STOCK_SELECTION,
            priority=TaskPriority.NORMAL,
            max_retries=3,
            metadata={
                "workflow_id": workflow_id,
                "step": 6,
                "step_name": "智能选股",
                "estimated_duration_minutes": 5,
                "as_of_date": datetime.date.today().isoformat(),
                "max_selections": 20,
                # 生产主线：一次输出 4 个 Trader 的候选列表。
                # 自 2026-03-27 起，explorer 默认配额也收敛到与其他 trader 一致的 200/20，
                # 避免“结构修复型”仍沿用旧的超宽探索配额。
                "trader_types": [
                    "stable",
                    "trend",
                    "opportunistic",
                    "explorer",
                ],
                "max_selections_by_trader": {
                    "stable": 20,
                    "trend": 20,
                    "opportunistic": 20,
                    "explorer": 20,
                },
                # 候选预收敛：默认使用 fundamental_summary.ranked_symbols 的前 200 个
                "max_candidate_symbols": 200,
            },
            # 生产主线：选股属于决策任务，不应被“对手盘验证/监控任务”阻断；
            # 对手盘验证改为并行任务，失败不影响当日选股/信号/计划产出。
            depends_on=[task_fundamental.task_id],
            dependent_tasks=[],
        )

        # 任务7: Trader 计划导出（18:15, 可在配置中调整业务时间）
        task_trader_plan = DataUpdateTask(
            task_id=f"{workflow_id}_trader_plan_export",
            task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
            priority=TaskPriority.LOW,
            max_retries=3,
            metadata={
                "workflow_id": workflow_id,
                "gate_version_id": "gate_v1_preview",
                "prefer_governed_output": False,
                "step": 7,
                "step_name": "Trader计划导出",
                "estimated_duration_minutes": 5,
                # 默认按当天日期生成计划, 输出路径与 handler 中保持一致
                "as_of_date": datetime.date.today().isoformat(),
                "plan_output_root": "reports/trader_plans",
                # daily_workflow is a production-chain orchestrator:
                # regenerate plans deterministically on reruns (same date) to
                # reflect latest selection/SSOT snapshots and avoid stale no_signals.
                "plan_generation": {"mode": "force_regenerate"},
                # 不可交易条件硬门禁（facts-only + fail-fast）：要求关键快照存在（停牌/涨跌停），
                # 避免在“可执行性证据缺失”时继续生成计划。
                "trade_executability_snapshot_gate_enabled": True,
                # 生产主线：按 4 个 Trader 类型分别生成计划文件
                # （候选池由 stock_selection_by_trader 约束）
                "trader_types": [
                    "stable",
                    "trend",
                    "opportunistic",
                    "explorer",
                ],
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
                "step": 71,
                "step_name": "每日交易简报",
                "estimated_duration_minutes": 1,
                "as_of_date": datetime.date.today().isoformat(),
                "top_n": 3,
            },
            depends_on=[task_trader_plan.task_id],
            dependent_tasks=[],
        )

        # 任务8: D1/D2 证据链护栏（18:18, TRADER_PLAN_EXPORT 之后）
        task_d1d2_evidence_check = DataUpdateTask(
            task_id=f"{workflow_id}_d1d2_evidence_check",
            task_type=DataUpdateTaskType.D1D2_EVIDENCE_CHECK,
            priority=TaskPriority.NORMAL,
            max_retries=1,  # 护栏任务：失败应尽快显式暴露，避免无意义重试堆积
            metadata={
                "workflow_id": workflow_id,
                "step": 8,
                "step_name": "D1/D2证据链护栏",
                "estimated_duration_minutes": 1,
                # 与计划导出保持一致：默认按当天日期；但护栏内部会按计划目录/交易日历做安全对齐
                "as_of_date": datetime.date.today().isoformat(),
                "plan_root": "reports/trader_plans",
                "offline_eval_last": "runtime_data/trading_plan_offline_eval_last.json",
            },
            depends_on=[task_trader_plan.task_id],
            dependent_tasks=[],
        )

        # 任务9: 信号导出（基于计划, 18:20）
        # 说明：
        # - 只导出“可回放证据文件”（CSV + gate preview facts）供 UI/审计；
        # - 禁止在此任务内把候选列表等权变交易语义（交易语义必须来自 TraderPlan）。
        task_signal = DataUpdateTask(
            task_id=f"{workflow_id}_signal",
            task_type=DataUpdateTaskType.SIGNAL_GENERATION,
            priority=TaskPriority.NORMAL,
            max_retries=3,
            metadata={
                "workflow_id": workflow_id,
                "step": 9,
                "step_name": "信号导出(基于计划)",
                "estimated_duration_minutes": 5,
                "as_of_date": datetime.date.today().isoformat(),
                "plan_output_root": "reports/trader_plans",
                # 兼容期：保留 output_path 字段，值为逻辑子路径，实际物理路径由 PathService 解析
                "output_path": "runtime_data/daily_signals",
            },
            depends_on=[task_d1d2_evidence_check.task_id],
            dependent_tasks=[],
        )

        # 设置下游任务依赖（反向链接）
        task_data_collection.dependent_tasks = [task_market_env_daily_facts.task_id]
        task_market_env_daily_facts.dependent_tasks = [task_stock_pool.task_id, task_market_env_regime_similarity.task_id]
        task_stock_pool.dependent_tasks = [task_fundamental.task_id]
        # 基本面分析完成后并行触发：对手盘验证（监控） + 智能选股（决策）
        task_fundamental.dependent_tasks = [task_opponent.task_id, task_selection.task_id]
        task_selection.dependent_tasks = [task_trader_plan.task_id]
        task_trader_plan.dependent_tasks = [task_d1d2_evidence_check.task_id, task_trading_plan_brief.task_id]
        task_d1d2_evidence_check.dependent_tasks = [task_signal.task_id]

        # 将起点任务添加到队列（其他任务由DAG自动触发）
        self._queue_task(task_data_collection)

        # 将其他任务存储到待触发队列（等待前序任务完成）
        with self.lock:
            if not hasattr(self, "pending_workflow_tasks"):
                self.pending_workflow_tasks = {}

            self.pending_workflow_tasks[task_market_env_daily_facts.task_id] = task_market_env_daily_facts
            self.pending_workflow_tasks[task_market_env_regime_similarity.task_id] = task_market_env_regime_similarity
            self.pending_workflow_tasks[task_stock_pool.task_id] = task_stock_pool
            self.pending_workflow_tasks[task_fundamental.task_id] = task_fundamental
            self.pending_workflow_tasks[task_opponent.task_id] = task_opponent
            self.pending_workflow_tasks[task_selection.task_id] = task_selection
            self.pending_workflow_tasks[task_trader_plan.task_id] = task_trader_plan
            self.pending_workflow_tasks[task_trading_plan_brief.task_id] = task_trading_plan_brief
            self.pending_workflow_tasks[task_d1d2_evidence_check.task_id] = task_d1d2_evidence_check
            self.pending_workflow_tasks[task_signal.task_id] = task_signal

        logger.info(f"每日工作流已创建: {workflow_id}")
        logger.info("  - 任务1: 数据采集（起点）")
        logger.info("  - 任务2: 市场环境日级缓存刷新 [依赖: 数据采集]")
        logger.info("  - 任务2.1: 历史相似环境检索 [依赖: 市场环境日级缓存刷新]")
        logger.info("  - 任务3: 股票池更新 [依赖: 市场环境日级缓存刷新]")
        logger.info("  - 任务4: 基本面分析 [依赖: 股票池更新]")
        logger.info("  - 任务5: 对手盘分析 [依赖: 基本面分析]")
        logger.info("  - 任务6: 智能选股 [依赖: 基本面分析]（与对手盘分析并行）")
        logger.info("  - 任务7: Trader计划导出 [依赖: 智能选股]")
        logger.info("  - 任务7.1: 每日交易简报 [依赖: Trader计划导出]")
        logger.info("  - 任务8: D1/D2证据链护栏 [依赖: Trader计划导出]")
        logger.info("  - 任务9: 信号导出(基于计划) [依赖: D1/D2证据链护栏]")
        logger.info("=" * 60)

    def _create_training_schedule_tasks(
        self,
        *,
        as_of_date: str | None = None,
        trigger_source: str = "training_schedule_runner",
        base_metadata: dict[str, Any] | None = None,
    ) -> int:
        """根据 training_schedule.json 创建当日需要执行的 RL_TRAINING 任务。

        设计原则:
        - 以 config/training_schedule.json 为唯一计划来源, 不在此处硬编码 Trader 集合;
        - 仅对 enabled=true 的 Trader 创建任务;
        - 对 frequency/dow 采用保守匹配, 避免误触发未定义频率。
        """
        try:
            schedule_cfg: dict[str, Any] = {}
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
                except Exception:
                    as_of_day = datetime.date.today()
            else:
                as_of_day = datetime.date.today()
            now = datetime.datetime.combine(as_of_day, datetime.time.min)
            weekday = now.strftime("%a").upper()  # MON/TUE/WED/...

            created = 0
            for trader_type, cfg in schedule_cfg.items():
                if not isinstance(cfg, dict):
                    continue
                if not cfg.get("enabled", True):
                    continue

                frequency = str(cfg.get("frequency", "") or "").lower()
                day_of_week = str(cfg.get("day_of_week", "") or "").upper()

                # 频率匹配: weekly 时要求 day_of_week 与今天匹配; daily 则每天均可
                if frequency == "weekly":
                    if not day_of_week or day_of_week != weekday:
                        continue
                elif frequency == "daily":
                    pass  # 每日均执行
                else:
                    # 未知频率: 保守起见不触发
                    continue

                # 透传训练计划配置到 task.metadata（用于可复现/可调参），但不包含调度字段本身。
                metadata: dict[str, Any] = dict(base_metadata or {})
                metadata["schedule_source"] = "training_schedule.json"
                metadata["training_schedule_trigger_source"] = str(trigger_source or "training_schedule_runner")
                metadata["schedule_weekday"] = weekday
                metadata["schedule_date"] = as_of_day.isoformat()
                for k, v in cfg.items():
                    if k in ("enabled", "frequency", "day_of_week"):
                        continue
                    metadata[str(k)] = v
                metadata["as_of_date"] = as_of_day.isoformat()

                # MoESelector 使用专门的 MOE_TRAINING 任务类型，其余 Trader 仍走 RL_TRAINING 主线
                if trader_type == "MoESelector":
                    metadata["trainer_type"] = "MoESelector"
                    self.create_task(
                        DataUpdateTaskType.MOE_TRAINING,
                        priority=TaskPriority.NORMAL,
                        metadata=metadata,
                    )
                else:
                    metadata["trader_type"] = trader_type
                    metadata.setdefault("schedule_mode", "formal")
                    metadata.setdefault(
                        "observation_schema_version",
                        str(
                            metadata.get("observation_schema_version")
                            or metadata.get("observation_profile")
                            or RL_OBSERVATION_SCHEMA_VERSION_FORMAL
                        ),
                    )
                    self.create_task(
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
        except Exception as e:  # pragma: no cover - 防御性兜底
            logger.error(f"执行训练计划时发生错误: {e}", exc_info=True)
            return 0

    def _create_weekly_env_training_workflow(self) -> None:
        """创建周度环境训练 -> 训练计划执行器串行工作流。

        人话：
        - 先训练 market_env，再训练 sector_env，最后再批量创建本周 RL 训练任务；
        - 避免三类重任务在单机上抢同一批 CPU / 磁盘资源。
        """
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

        task_training_runner = DataUpdateTask(
            task_id=f"{workflow_id}_training_schedule_runner",
            task_type=DataUpdateTaskType.TRAINING_SCHEDULE_RUNNER,
            priority=TaskPriority.NORMAL,
            max_retries=1,
            metadata={
                "workflow_id": workflow_id,
                "step": 3,
                "step_name": "训练计划执行器",
                "estimated_duration_minutes": 1,
                "as_of_date": as_of_date,
                "training_chain_source": "weekly_env_training_workflow",
                "require_sector_env_calibration_ready": True,
            },
            depends_on=[task_sector_env.task_id],
            dependent_tasks=[],
        )

        task_market_env.dependent_tasks = [task_sector_env.task_id]
        task_sector_env.dependent_tasks = [task_training_runner.task_id]

        self._queue_task(task_market_env)
        with self.lock:
            if not hasattr(self, "pending_workflow_tasks"):
                self.pending_workflow_tasks = {}
            self.pending_workflow_tasks[task_sector_env.task_id] = task_sector_env
            self.pending_workflow_tasks[task_training_runner.task_id] = task_training_runner

    def _create_weekly_lgbm_training_workflow(self) -> None:
        """创建周度 LGBM 串行工作流：先补股性，再触发正式 LGBM 周训。"""
        logger.info("=" * 60)
        logger.info("创建周度 LGBM 训练工作流")
        logger.info("=" * 60)

        workflow_id = f"weekly_lgbm_training_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"
        as_of_date = datetime.date.today().isoformat()
        schedule_job_id = "stock_selection_lgbm_weekly_workflow"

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
                "estimated_duration_minutes": 30,
                "as_of_date": as_of_date,
                "training_chain_source": "stock_selection_lgbm_weekly_workflow",
                "risk_adjusted_label": True,
                "industry_neutral_label": True,
            },
            depends_on=[task_stock_behavior.task_id],
            dependent_tasks=[],
        )

        task_stock_behavior.dependent_tasks = [task_lgbm_training.task_id]

        self._queue_task(task_stock_behavior)
        with self.lock:
            if not hasattr(self, "pending_workflow_tasks"):
                self.pending_workflow_tasks = {}
            self.pending_workflow_tasks[task_lgbm_training.task_id] = task_lgbm_training

        logger.info("周度环境训练工作流已创建: %s", workflow_id)
        logger.info("  - 任务1: MarketEnv训练（起点）")
        logger.info("  - 任务2: SectorEnv训练 [依赖: MarketEnv训练]")
        logger.info("  - 任务3: 训练计划执行器 [依赖: SectorEnv训练]")

    def _trigger_dependent_tasks(self, completed_task: DataUpdateTask) -> None:
        """触发已完成任务的下游依赖任务。

        Args:
            completed_task: 已完成的任务
        """
        if not completed_task.dependent_tasks:
            logger.debug(f"任务 {completed_task.task_id} 无下游依赖任务")
            return

        if completed_task.status != TaskStatus.COMPLETED:
            logger.warning(
                f"任务 {completed_task.task_id} 未成功完成"
                f"（状态: {completed_task.status}），下游任务将不会触发"
            )
            return

        with self.lock:
            if not hasattr(self, "pending_workflow_tasks"):
                logger.warning("未找到待触发任务队列")
                return

            for dependent_task_id in completed_task.dependent_tasks:
                if dependent_task_id in self.pending_workflow_tasks:
                    dependent_task = self.pending_workflow_tasks[dependent_task_id]

                    # 检查所有依赖是否都已完成
                    all_deps_completed = all(
                        self._is_task_completed(dep_id) for dep_id in dependent_task.depends_on
                    )

                    if all_deps_completed:
                        step_name = dependent_task.metadata.get(
                            "step_name", dependent_task.task_type.value
                        )
                        logger.info(f"✅ 触发下游任务: {step_name} (所有依赖已完成)")
                    else:
                        logger.debug(f"下游任务 {dependent_task_id} 仍有未完成的依赖，暂不触发")
                else:
                    logger.warning(f"下游任务 {dependent_task_id} 未在待触发队列中")

    def _is_task_completed(self, task_id: str) -> bool:
        """检查任务是否已成功完成。

        Args:
            task_id: 任务ID

        Returns:
            bool: 是否已完成
        """
        # 检查已完成任务列表
        if task_id in self.completed_tasks:
            return self.completed_tasks[task_id].status == TaskStatus.COMPLETED

        # 检查运行中任务（不应该在这里）
        if task_id in self.running_tasks:
            return False

        # 检查队列中的任务（不应该在这里）
        for queue in self.task_queues.values():
            for task in queue:
                if task.task_id == task_id:
                    return False

        return False

    # ===== 业务任务执行方法 =====
