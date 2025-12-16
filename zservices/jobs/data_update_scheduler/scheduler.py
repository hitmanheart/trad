"""数据更新调度器实现，保持原日志/契约，内部逻辑拆分到子模块。"""

from __future__ import annotations

import datetime
import json
import logging
import math
import os
import threading
import uuid
from collections import deque
from pathlib import Path
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from config.path_service import get_path_service
from share.tasks.task_scheduler import BaseTaskScheduler
from share.types import TaskStatus
from zservices.data.market_data_loader import load_equity_market_snapshot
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
    DEFAULT_TRADER_PLAN_ROOT,
)
from .scheduler_settings_service import is_daily_scheduler_enabled
from .runner import enqueue_task, execute_task, get_runnable_tasks, start_task_execution
from .state_store import DataUpdateTask
from .task_defs import DataUpdateTaskType, TaskPriority, _DEFAULT_TASK_PARAMS, _TASK_TYPE_PARAMS

logger = logging.getLogger(__name__)


class DataUpdateSchedulerConfig:
    """数据更新调度器配置"""

    def __init__(
        self,
        max_concurrent_tasks: int = DEFAULT_MAX_CONCURRENT_TASKS,
        history_dir: str = DEFAULT_HISTORY_DIR,
        schedule_config: dict[str, str] | None = None,
        queue_check_interval: int = DEFAULT_QUEUE_CHECK_INTERVAL,
        task_timeout: int = DEFAULT_TASK_TIMEOUT,
        enable_retry: bool = True,
        retry_delay: int = DEFAULT_RETRY_DELAY,
        history_retention_days: int = DEFAULT_HISTORY_RETENTION_DAYS,
    ) -> None:
        self.max_concurrent_tasks = max_concurrent_tasks
        self.history_dir = history_dir
        self.schedule_config = dict(schedule_config) if schedule_config else dict(
            DEFAULT_SCHEDULE_CONFIG
        )
        self.queue_check_interval = queue_check_interval
        self.task_timeout = task_timeout
        self.enable_retry = enable_retry
        self.retry_delay = retry_delay
        self.history_retention_days = history_retention_days


class DataUpdateScheduler(BaseTaskScheduler):
    """数据更新调度器（实现保持不变）"""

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
                cache_root = get_path_service().get_cache_path("data")
                history_path = cache_root / "data_update_history"
            else:
                history_path = Path(history_dir)
        except Exception:
            history_path = Path(history_dir)

        history_path.mkdir(parents=True, exist_ok=True)
        self.config.history_dir = str(history_path)
        self.task_queues = {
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
        BaseTaskScheduler.__init__(  # type: ignore[misc]
            self,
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
                trace_id = getattr(context, "metadata", {}).get("trace_id") if hasattr(
                    context, "metadata"
                ) else None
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
        # Trader 计划导出任务: 调用统一计划生成入口并输出汇总报表
        handlers[DataUpdateTaskType.TRADER_PLAN_EXPORT] = _make_business_handler(
            self._execute_trader_plan_export
        )
        # RL 训练任务: 通过统一调度入口触发 Trader 内 RL 训练
        handlers[DataUpdateTaskType.RL_TRAINING] = _make_business_handler(
            self._execute_rl_training_task
        )
        # MarketEnv 模型训练任务: 触发 MarketEnv 环境模型离线训练
        handlers[DataUpdateTaskType.MARKET_ENV_TRAINING] = _make_business_handler(
            self._execute_market_env_training_task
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

        return handlers

    def initialize(self):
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

        # 每日工作流入口：直接创建一条 6 步 DAG 工作流，而不是简单的单任务
        if job_id == "daily_workflow":
            self._create_daily_workflow()
            return

        # 训练计划执行器: 按 training_schedule.json 创建当日需要执行的 RL_TRAINING 任务
        if job_id == "training_schedule_runner":
            self._create_training_schedule_tasks()
            return

        job_mapping = {
            "daily_basic_update": DataUpdateTaskType.DAILY_BASIC,
            "stock_price_update": DataUpdateTaskType.STOCK_PRICE,
            "news_data_update": DataUpdateTaskType.NEWS_DATA,
            "weekly_redownload": DataUpdateTaskType.STOCK_PRICE,
            "monthly_trading_calendar_update": DataUpdateTaskType.TRADING_CALENDAR,
            "candidate_generation_governance": DataUpdateTaskType.CANDIDATE_GENERATION_GOVERNANCE,
            "moe_canary_governance": DataUpdateTaskType.MOE_CANARY_GOVERNANCE,
        }
        task_type = job_mapping.get(job_id)
        if task_type:
            params = _TASK_TYPE_PARAMS.get(task_type, _DEFAULT_TASK_PARAMS)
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
    def _handle_stock_price_update(self, task: DataUpdateTask, context):
        logger.info(f"处理股票价格更新任务: {task.task_id}")
        # 使用统一数据操作服务触发一次“最近 N 天覆盖式”统一下载
        try:
            from zservices.governance.adapters.data_operation_service_adapter import (
                DataOperationServiceAdapter,
            )

            # 适配器内部会使用统一配置系统 v2 默认管理器, 不再直接依赖旧版 UnifiedConfigManager
            adapter = DataOperationServiceAdapter()

            result = adapter.trigger_unified_download(dry_run=False)

            # 将关键信息写入任务元数据，便于后续追踪
            task.metadata.setdefault("data_collection", {})
            task.metadata["data_collection"].update(
                {
                    "success": result.get("success", False),
                    "trace_id": result.get("trace_id"),
                    # 兼容 dry-run/实际执行两种返回结构
                    "missing_count": result.get("missing_count", result.get("total_gaps")),
                    "action": result.get("action"),
                }
            )
            logger.info(
                "统一数据下载任务完成: success=%s, trace_id=%s",
                task.metadata["data_collection"]["success"],
                task.metadata["data_collection"]["trace_id"],
            )
        except Exception as e:  # pragma: no cover - 依赖外部环境，保持兜底日志
            logger.error(f"统一数据下载任务执行失败: {e}", exc_info=True)
            task.error_message = str(e)
            # 抛出异常交由调度器的重试/失败逻辑处理
            raise

    def _handle_share_capital_update(self, task: DataUpdateTask, context):
        """股本更新任务占位实现。

        说明：
        - 股本（share_capital）数据已经纳入统一“最近 N 天覆盖式下载”主线，默认由
          stock_price_update 等统一任务负责维护；
        - 为避免“第二路真相源”，默认调度配置中已移除 share_capital_update 定时任务；
        - 本 handler 保留仅用于兼容可能存在的手工/脚本触发场景，不再推荐作为独立调度路径。
        """
        logger.info("接收到股本更新任务: %s（当前仅记录日志，不执行独立下载）", task.task_id)
        # 占位：轻微等待以保留与历史实现类似的行为，不做实际数据操作。
        threading.Event().wait(1)

    def _handle_news_data_update(self, task: DataUpdateTask, context):
        logger.info(f"处理新闻数据更新任务: {task.task_id}")
        # 暂时复用统一数据下载主线，以保证 NEWS_DATA 任务不会成为空实现
        try:
            from zservices.governance.adapters.data_operation_service_adapter import (
                DataOperationServiceAdapter,
            )

            adapter = DataOperationServiceAdapter()

            result = adapter.trigger_unified_download(dry_run=False)

            task.metadata.setdefault("news_data_collection", {})
            task.metadata["news_data_collection"].update(
                {
                    "success": result.get("success", False),
                    "trace_id": result.get("trace_id"),
                    "missing_count": result.get("missing_count", result.get("total_gaps")),
                    "action": result.get("action"),
                }
            )
            logger.info(
                "新闻数据统一下载任务完成: success=%s, trace_id=%s",
                task.metadata["news_data_collection"]["success"],
                task.metadata["news_data_collection"]["trace_id"],
            )
        except Exception as e:  # pragma: no cover
            logger.error(f"新闻数据统一下载任务执行失败: {e}", exc_info=True)
            task.error_message = str(e)
            raise

    def _handle_index_update(self, task: DataUpdateTask, context):
        logger.info(f"处理指数数据更新任务: {task.task_id}")
        threading.Event().wait(2)

    def _handle_financial_data_update(self, task: DataUpdateTask, context):
        logger.info(f"处理财务数据更新任务: {task.task_id}")
        threading.Event().wait(3)

    def _handle_trading_calendar_update(self, task: DataUpdateTask, context):
        """交易日历更新任务：调用 DataDownloadWebService 刷新稳定交易日历。

        语义：
        - 按月度计划刷新过去 N 年 + 未来 M 个月的交易日历；
        - 统一复用 DataDownloadWebService.refresh_trading_calendar 能力，避免再造下载路径；
        - 失败时抛出异常，由调度器统一标记任务失败并按配置重试。
        """
        logger.info("处理交易日历更新任务: %s", task.task_id)
        trace_id = getattr(getattr(context, "metadata", {}), "get", lambda *_: None)("trace_id")
        if not trace_id:
            from zinfra.base.audit import generate_trace_id

            trace_id = generate_trace_id()
        try:
            from zservices.data.data_download_web_service.service import DataDownloadWebService

            svc = DataDownloadWebService()
            # 与历史设计对齐：回溯 5 年 + 未来 2 个月
            result = svc.refresh_trading_calendar(years_past=5.0, months_future=2)
            task.metadata.setdefault("trading_calendar_refresh", {})
            task.metadata["trading_calendar_refresh"].update(
                {
                    "status": result.get("status"),
                    "row_count": result.get("row_count"),
                    "version_date": result.get("version_date"),
                    "time_range": result.get("time_range"),
                    "file_path": result.get("file_path"),
                    "source": result.get("source"),
                    "trace_id": trace_id,
                }
            )
            if result.get("status") != "success":
                msg = f"交易日历刷新失败: {result.get('error') or 'unknown error'}"
                logger.error("[%s] %s", trace_id, msg)
                task.error_message = msg
                # 抛出异常交由调度器错误处理/重试
                raise RuntimeError(msg)
            logger.info(
                "[%s] 交易日历刷新成功: rows=%s, version=%s, range=%s",
                trace_id,
                result.get("row_count"),
                result.get("version_date"),
                result.get("time_range"),
            )
        except Exception as e:  # pragma: no cover - 外部服务/环境相关错误统一兜底
            logger.error("交易日历更新任务执行失败: %s", e, exc_info=True)
            if not task.error_message:
                task.error_message = str(e)
            raise

    def _handle_daily_basic_update(self, task: DataUpdateTask, context):
        logger.info(f"处理基本面数据更新任务: {task.task_id}")
        # 每日工作流的具体执行由 daily_workflow 任务链承担，
        # 此处暂不再通过 ServiceOrchestrator 触发“隐式工作流”。
        logger.warning("daily_basic_update 当前不再隐式触发每日工作流，仅保留数据更新占位")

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
        17:30 数据采集 → 股票池更新 → 基本面分析 → (对手盘验证 ⟂ 智能选股) → 信号生成 → Trader计划导出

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
            },
            depends_on=[],  # 无依赖，作为起点
            dependent_tasks=[],  # 将在下面设置
        )

        # 任务2: 股票池更新（17:40）
        task_stock_pool = DataUpdateTask(
            task_id=f"{workflow_id}_stock_pool",
            task_type=DataUpdateTaskType.STOCK_POOL_UPDATE,
            priority=TaskPriority.HIGH,
            max_retries=3,  # 业务任务：3次重试
            metadata={
                "workflow_id": workflow_id,
                "step": 2,
                "step_name": "股票池更新",
                "estimated_duration_minutes": 5,
                "min_stock_count": 2000,
            },
            depends_on=[task_data_collection.task_id],
            dependent_tasks=[],
        )

        # 任务3: 基本面分析（17:45）
        task_fundamental = DataUpdateTask(
            task_id=f"{workflow_id}_fundamental",
            task_type=DataUpdateTaskType.FUNDAMENTAL_ANALYSIS,
            priority=TaskPriority.HIGH,
            max_retries=3,
            metadata={
                "workflow_id": workflow_id,
                "step": 3,
                "step_name": "基本面分析",
                "estimated_duration_minutes": 10,
                "trader_types": ["stable", "trend", "opportunistic"],
            },
            depends_on=[task_stock_pool.task_id],
            dependent_tasks=[],
        )

        # 任务4: 对手盘分析（17:55）⭐ 核心
        task_opponent = DataUpdateTask(
            task_id=f"{workflow_id}_opponent",
            task_type=DataUpdateTaskType.OPPONENT_ANALYSIS,
            priority=TaskPriority.HIGH,
            max_retries=3,
            metadata={
                "workflow_id": workflow_id,
                "step": 4,
                "step_name": "对手盘分析",
                "estimated_duration_minutes": 15,
                "min_confidence": 0.6,
            },
            depends_on=[task_fundamental.task_id],
            dependent_tasks=[],
        )

        # 任务5: 智能选股（18:10）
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
                "as_of_date": datetime.date.today().isoformat(),
                "max_selections": 20,
                # 生产主线：一次输出 4 个 Trader 的候选列表（explorer 配额更大）
                "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                "max_selections_by_trader": {
                    "stable": 20,
                    "trend": 20,
                    "opportunistic": 20,
                    "explorer": 60,
                },
                # 候选预收敛：默认使用 fundamental_summary.ranked_symbols 的前 200 个
                "max_candidate_symbols": 200,
            },
            # 生产主线：选股属于决策任务，不应被“对手盘验证/监控任务”阻断；
            # 对手盘验证改为并行任务，失败不影响当日选股/信号/计划产出。
            depends_on=[task_fundamental.task_id],
            dependent_tasks=[],
        )

        # 任务6: 信号生成（18:15）
        task_signal = DataUpdateTask(
            task_id=f"{workflow_id}_signal",
            task_type=DataUpdateTaskType.SIGNAL_GENERATION,
            priority=TaskPriority.NORMAL,
            max_retries=3,
            metadata={
                "workflow_id": workflow_id,
                "step": 6,
                "step_name": "交易信号生成",
                "estimated_duration_minutes": 5,
                "as_of_date": datetime.date.today().isoformat(),
                # 兼容期：保留 output_path 字段，值为逻辑子路径，实际物理路径由 PathService 解析
                "output_path": "runtime_data/daily_signals",
            },
            depends_on=[task_selection.task_id],
            dependent_tasks=[],
        )

        # 任务7: Trader 计划导出（18:20, 可在配置中调整业务时间）
        task_trader_plan = DataUpdateTask(
            task_id=f"{workflow_id}_trader_plan_export",
            task_type=DataUpdateTaskType.TRADER_PLAN_EXPORT,
            priority=TaskPriority.LOW,
            max_retries=3,
            metadata={
                "workflow_id": workflow_id,
                "step": 7,
                "step_name": "Trader计划导出",
                "estimated_duration_minutes": 5,
                # 默认按当天日期生成计划, 输出路径与 handler 中保持一致
                "as_of_date": datetime.date.today().isoformat(),
                "plan_output_root": "reports/trader_plans",
                "plan_generation": {"mode": "generate_if_missing"},
                # 生产主线：按 4 个 Trader 类型分别生成计划文件（候选池由 stock_selection_by_trader 约束）
                "trader_types": ["stable", "trend", "opportunistic", "explorer"],
            },
            depends_on=[task_signal.task_id],
            dependent_tasks=[],
        )

        # 设置下游任务依赖（反向链接）
        task_data_collection.dependent_tasks = [task_stock_pool.task_id]
        task_stock_pool.dependent_tasks = [task_fundamental.task_id]
        # 基本面分析完成后并行触发：对手盘验证（监控） + 智能选股（决策）
        task_fundamental.dependent_tasks = [task_opponent.task_id, task_selection.task_id]
        task_selection.dependent_tasks = [task_signal.task_id]
        task_signal.dependent_tasks = [task_trader_plan.task_id]

        # 将起点任务添加到队列（其他任务由DAG自动触发）
        self._queue_task(task_data_collection)

        # 将其他任务存储到待触发队列（等待前序任务完成）
        with self.lock:
            if not hasattr(self, "pending_workflow_tasks"):
                self.pending_workflow_tasks = {}

            self.pending_workflow_tasks[task_stock_pool.task_id] = task_stock_pool
            self.pending_workflow_tasks[task_fundamental.task_id] = task_fundamental
            self.pending_workflow_tasks[task_opponent.task_id] = task_opponent
            self.pending_workflow_tasks[task_selection.task_id] = task_selection
            self.pending_workflow_tasks[task_signal.task_id] = task_signal
            self.pending_workflow_tasks[task_trader_plan.task_id] = task_trader_plan

        logger.info(f"每日工作流已创建: {workflow_id}")
        logger.info("  - 任务1: 数据采集（起点）")
        logger.info("  - 任务2: 股票池更新 [依赖: 数据采集]")
        logger.info("  - 任务3: 基本面分析 [依赖: 股票池更新]")
        logger.info("  - 任务4: 对手盘分析 [依赖: 基本面分析]")
        logger.info("  - 任务5: 智能选股 [依赖: 对手盘分析]")
        logger.info("  - 任务6: 信号生成 [依赖: 智能选股]")
        logger.info("  - 任务7: Trader计划导出 [依赖: 信号生成]")
        logger.info("=" * 60)

    def _create_training_schedule_tasks(self) -> None:
        """根据 training_schedule.json 创建当日需要执行的 RL_TRAINING 任务。

        设计原则:
        - 以 config/training_schedule.json 为唯一计划来源, 不在此处硬编码 Trader 集合;
        - 仅对 enabled=true 的 Trader 创建任务;
        - 对 frequency/dow 采用保守匹配, 避免误触发未定义频率。
        """
        try:
            from zservices.training.training_schedule_status_service import (
                load_training_schedule,
            )

            schedule_cfg = load_training_schedule()
            if not schedule_cfg:
                logger.info("训练计划为空, 本次不创建 RL_TRAINING 任务。")
                return

            now = datetime.datetime.now()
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

                window_days = cfg.get("window_days")
                metadata = {
                    "window_days": window_days,
                    "schedule_source": "training_schedule.json",
                }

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
                    self.create_task(
                        DataUpdateTaskType.RL_TRAINING,
                        priority=TaskPriority.NORMAL,
                        metadata=metadata,
                    )
                created += 1

            logger.info(
                "训练计划执行器本次创建训练任务数: %s (日期: %s, weekday=%s)",
                created,
                now.date().isoformat(),
                weekday,
            )
        except Exception as e:  # pragma: no cover - 防御性兜底
            logger.error(f"执行训练计划时发生错误: {e}", exc_info=True)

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

    def _execute_stock_pool_update(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行股票池更新任务。

        Args:
            task: 任务对象
            trace_id: 追踪ID

        Returns:
            bool: 是否成功
        """
        try:
            from trad_data.stock_pool_factory import StockPoolManagerFactory

            logger.info(f"[{trace_id}] 开始股票池更新...")

            factory = StockPoolManagerFactory.get_instance()
            spm = factory.get_stock_pool_manager(config_manager=None)

            # 确保初始化
            if not spm.is_initialized:
                spm.initialize()

            # 获取股票池：统一使用核心 Universe（V1 单一策略）
            stock_pool = spm.get_stock_pool()

            if stock_pool is None or stock_pool.empty:
                task.error_message = "股票池为空"
                logger.error(f"[{trace_id}] 股票池更新失败: 股票池为空")
                return False

            # 检查最小股票数
            min_count = task.metadata.get("min_stock_count", 2000)
            if len(stock_pool) < min_count:
                logger.warning(
                    f"[{trace_id}] 股票池数量({len(stock_pool)})低于预期({min_count})"
                )

            logger.info(f"[{trace_id}] 股票池更新成功: {len(stock_pool)}只股票")
            return True

        except Exception as e:  # pragma: no cover - 原始实现保持
            logger.error(f"[{trace_id}] 股票池更新失败: {e}", exc_info=True)
            task.error_message = str(e)
            return False

    def _execute_rl_training_task(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行 Trader 级 RL 训练任务。

        当前版本:
        - 通过 zservices.ai.rl_training_scheduler.run_scheduled_training_task
          触发 TrainingService.start_training;
        - 训练执行历史由 TrainingService 统一写入 runtime_data/training_history.json,
          供 TrainingScheduleStatusService / System Overview 消费。

        元数据约定 (task.metadata):
        - trader_type: Trader 类型字符串, 如 \"StableTrader\" (必填, 无则默认 StableTrader);
        - window_days: 可选, 训练窗口天数, 若缺失则尝试从 training_schedule.json 中读取,
          再缺失时退回默认 90;
        - 其他字段: 透传到 TrainingRequest.metadata 中, 如 workflow_id / trace_id 等。
        """
        try:
            from zservices.ai.rl_training_scheduler import run_scheduled_training_task
            from zservices.training.training_schedule_status_service import (
                load_training_schedule,
            )

            trader_type = task.metadata.get("trader_type") or "StableTrader"
            window_days = task.metadata.get("window_days")

            # 若未显式指定 window_days, 尝试从 training_schedule.json 中读取
            if window_days is None:
                try:
                    schedule_cfg = load_training_schedule()
                    cfg = schedule_cfg.get(trader_type, {})
                    if isinstance(cfg, dict) and "window_days" in cfg:
                        window_days = cfg.get("window_days")
                except Exception:  # pragma: no cover - 防御性兜底
                    window_days = None

            # 组装额外 metadata, 将 trace_id/任务 ID 等透传给训练服务
            extra_meta: dict[str, Any] = dict(task.metadata or {})
            extra_meta.setdefault("trace_id", trace_id)
            extra_meta.setdefault("workflow_id", task.metadata.get("workflow_id"))
            extra_meta.setdefault("data_update_task_id", task.task_id)

            ok = run_scheduled_training_task(
                trader_type=trader_type,
                window_days=window_days,
                trigger_source="data_update_scheduler.rl_training_task",
                extra_metadata=extra_meta,
            )
            if not ok:
                msg = f"RL 训练任务触发失败 [trader_type={trader_type}]"
                logger.error(f"[{trace_id}] {msg}")
                task.error_message = msg
            else:
                logger.info(
                    "[%s] RL 训练任务已触发 [trader_type=%s, window_days=%s]",
                    trace_id,
                    trader_type,
                    window_days,
                )
            return ok

        except Exception as e:  # pragma: no cover - 防御性兜底
            logger.error(f"[{trace_id}] RL 训练任务执行失败: {e}", exc_info=True)
            task.error_message = str(e)
            return False

    def _execute_market_env_training_task(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行 MarketEnv 环境模型训练任务。

        当前版本：
        - 通过 zservices.market_env.training_runtime.run_scheduled_market_env_training_job
          触发一次离线训练 + 简单验证评估；
        - 训练/评估元数据写入 models/registry 下的 JSON 文件，供内省/监控消费。

        元数据约定 (task.metadata)：
        - window_days: 训练窗口天数，缺失时使用默认 365；
        - index_universe: 指数代码列表，如 ["000001.SH", "399001.SZ"]；
        - sampling_strategy: 可选采样策略标签，仅记录在元数据中；
        - as_of_date: 业务日期 (YYYY-MM-DD)，缺失时使用当前日期。
        """
        try:
            from zservices.market_env.training_runtime import (
                run_scheduled_market_env_training_job,
            )

            meta: dict[str, Any] = dict(task.metadata or {})
            window_days = int(meta.get("window_days", 365))
            index_universe = meta.get("index_universe") or []
            if not isinstance(index_universe, list):
                # 容忍逗号分隔字符串等简单形式
                if isinstance(index_universe, str):
                    index_universe = [
                        s.strip() for s in index_universe.split(",") if s.strip()
                    ]
                else:
                    index_universe = list(index_universe)

            sampling_strategy = meta.get("sampling_strategy")
            as_of_date = meta.get("as_of_date")

            extra_meta: dict[str, Any] = dict(meta)
            extra_meta.setdefault("trace_id", trace_id)
            extra_meta.setdefault("workflow_id", meta.get("workflow_id"))
            extra_meta.setdefault("data_update_task_id", task.task_id)

            result = run_scheduled_market_env_training_job(
                window_days=window_days,
                index_universe=index_universe or None,
                as_of_date=as_of_date,
                sampling_strategy=sampling_strategy,
                trigger_source="data_update_scheduler.market_env_training_task",
                extra_metadata=extra_meta,
            )

            ok = bool(result.get("success"))
            task.metadata["market_env_training"] = result

            if not ok:
                msg = result.get("error", "MarketEnv 训练任务失败")
                logger.error(f"[{trace_id}] {msg}")
                task.error_message = msg
            else:
                logger.info(
                    "[%s] MarketEnv 训练任务已完成 [version_id=%s, job_id=%s]",
                    trace_id,
                    result.get("version_id"),
                    result.get("job_id"),
                )

            return ok

        except Exception as e:  # pragma: no cover - 防御性兜底
            logger.error(f"[{trace_id}] MarketEnv 训练任务执行失败: {e}", exc_info=True)
            task.error_message = str(e)
            return False

    def _execute_moe_training_task(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行 MoE 选股器训练任务。

        当前版本：
        - 通过 zservices.training.moe_training_runtime.run_scheduled_moe_training_job
          回放 StockSelector 选股历史 + 生成 MoE 训练样本 + 执行一次联合训练；
        - 训练历史由 moe_training_runtime 写入 runtime_data/moe_training_history.json，
          供 TrainingScheduleStatusService / System Overview / 治理模块消费。

        元数据约定 (task.metadata)：
        - window_days: 可选，训练窗口天数，缺失时使用默认 90；
        - 其他字段: 透传到 MoE 训练任务元数据中（如 workflow_id / trace_id 等）。
        """
        try:
            from zservices.training.moe_training_runtime import run_scheduled_moe_training_job

            meta: dict[str, Any] = dict(task.metadata or {})
            window_days = meta.get("window_days")
            try:
                window_days_int: int | None = int(window_days) if window_days is not None else None
            except (TypeError, ValueError):
                window_days_int = None

            extra_meta: dict[str, Any] = dict(meta)
            extra_meta.setdefault("trace_id", trace_id)
            extra_meta.setdefault("workflow_id", meta.get("workflow_id"))
            extra_meta.setdefault("data_update_task_id", task.task_id)

            result = run_scheduled_moe_training_job(
                window_days=window_days_int,
                trigger_source="data_update_scheduler.moe_training_task",
                extra_metadata=extra_meta,
            )

            ok = bool(result.get("success"))
            task.metadata["moe_training"] = result

            if not ok:
                msg = result.get("error", "MoE 训练任务失败")
                logger.error(f"[{trace_id}] {msg}")
                task.error_message = msg
            else:
                logger.info(
                    "[%s] MoE 训练任务已完成 [window_days=%s, selection_records=%s, samples=%s]",
                    trace_id,
                    result.get("window_days"),
                    result.get("selection_record_count"),
                    result.get("sample_count"),
                )

            return ok

        except Exception as e:  # pragma: no cover - 防御性兜底
            logger.error(f"[{trace_id}] MoE 训练任务执行失败: {e}", exc_info=True)
            task.error_message = str(e)
            return False

    def _execute_candidate_generation_governance(self, task: DataUpdateTask, trace_id: str) -> bool:
        """每周 CandidateGeneration shadow 治理评估任务。

        目标：
        - 评估 current vs challenger 的 shadow 选股收益表现；
        - 通过最小门槛后自动晋升 challenger（swap current/challenger）；
        - 全过程不影响生产选股/信号/计划，只影响下一周 candidate_generation 的候选集合。
        """
        try:
            import datetime as _dt

            from zservices.trading.candidate_generation_config_registry import (
                get_candidate_generation_config_registry,
            )
            from zservices.trading.candidate_generation_governance_service import (
                evaluate_and_maybe_promote_candidate_generation,
            )

            as_of_date = task.metadata.get("as_of_date") or _dt.date.today().isoformat()
            env_tag = str(task.metadata.get("env_tag") or "global")

            horizon_days = int(task.metadata.get("horizon_days", 5) or 5)
            lookback_calendar_days = int(task.metadata.get("lookback_calendar_days", 45) or 45)
            min_samples = int(task.metadata.get("min_samples", 15) or 15)

            # 默认自动晋升（你不需要人工决策），但保留 dry_run 以便应急排查
            dry_run = bool(task.metadata.get("dry_run", False))

            # 确保注册表已 bootstrap（无文件时也能生成 baseline/challenger）
            reg = get_candidate_generation_config_registry(bootstrap=True)
            reg.ensure_bootstrap_defaults(env_tag=env_tag)

            decision = evaluate_and_maybe_promote_candidate_generation(
                as_of_date=str(as_of_date),
                env_tag=env_tag,
                horizon_days=horizon_days,
                lookback_calendar_days=lookback_calendar_days,
                min_samples=min_samples,
                dry_run=dry_run,
            )

            task.metadata["candidate_generation_governance"] = {
                "as_of_date": as_of_date,
                "env_tag": env_tag,
                "dry_run": dry_run,
                "decision": decision.__dict__,
            }

            # 快照落盘：便于不看日志也能快速确认“上次治理结论与原因”
            try:
                runtime_dir = os.path.join(self.config.history_dir, "..", "..", "runtime_data")
                os.makedirs(runtime_dir, exist_ok=True)
                snapshot = {
                    "as_of_date": as_of_date,
                    "env_tag": env_tag,
                    "dry_run": dry_run,
                    "generated_at": _dt.datetime.now().isoformat(),
                    "trace_id": trace_id,
                    "decision": decision.__dict__,
                }
                last_path = os.path.join(runtime_dir, "candidate_generation_governance_last.json")
                with open(last_path, "w", encoding="utf-8") as f:
                    json.dump(snapshot, f, ensure_ascii=False, indent=2)

                hist_dir = os.path.join(runtime_dir, "candidate_generation_governance_history")
                os.makedirs(hist_dir, exist_ok=True)
                dated_path = os.path.join(hist_dir, f"{as_of_date}_candidate_generation_governance.json")
                with open(dated_path, "w", encoding="utf-8") as f:
                    json.dump(snapshot, f, ensure_ascii=False, indent=2)
            except Exception as exc:  # pragma: no cover - 观测增强兜底
                logger.warning(
                    "[%s] 写入 CandidateGeneration 治理快照失败: %s",
                    trace_id,
                    exc,
                    exc_info=True,
                )

            logger.info(
                "[%s] CandidateGeneration 治理评估完成: action=%s, reason=%s, current=%s, challenger=%s",
                trace_id,
                decision.action,
                decision.reason,
                decision.current_version_id,
                decision.challenger_version_id,
            )
            return True

        except Exception as exc:  # pragma: no cover
            logger.error(
                "[%s] CandidateGeneration 治理评估任务失败: %s",
                trace_id,
                exc,
                exc_info=True,
            )
            task.error_message = str(exc)
            return False

    def _execute_moe_canary_governance(self, task: DataUpdateTask, trace_id: str) -> bool:
        """周期性执行 MoE Canary 门禁评估（必要时自动回滚 champion）。

        说明：
        - 本任务是“守护型治理”，不依赖人工脚本；
        - 评估口径由 `config/feature_flags.json` 的 `moe_selector.canary_config` 控制；
        - 无足够指标数据时，视为“可解释的不可评估”，不触发失败重试风暴。
        """
        try:
            from zservices.governance.moe_canary_release_service import (
                run_moe_canary_evaluation_and_maybe_rollback,
            )

            result = run_moe_canary_evaluation_and_maybe_rollback(
                trainer_type=str(task.metadata.get("trainer_type") or "MoESelector"),
                hours=int(task.metadata.get("hours", 24) or 24),
            )
            task.metadata["moe_canary"] = result

            # 低噪治理：即使 insufficient_metrics / 可解释失败，也写快照与 streak，便于排障与统计
            rollback_applied = bool(result.get("applied", False)) and str(result.get("decision", "")).upper() == "ROLLBACK"
            streaks: dict[str, object] = {}

            # 快照落盘：便于 System Introspection / 运维快速查看最近一次结果（含 streak）
            try:
                runtime_dir = os.path.join(self.config.history_dir, "..", "..", "runtime_data")
                os.makedirs(runtime_dir, exist_ok=True)

                last_path = os.path.join(runtime_dir, "moe_canary_last.json")
                prev: dict[str, object] = {}
                try:
                    if os.path.exists(last_path):
                        with open(last_path, encoding="utf-8") as f:
                            prev_any = json.load(f)
                            prev = prev_any if isinstance(prev_any, dict) else {}
                except Exception:
                    prev = {}

                prev_streaks = prev.get("streaks") if isinstance(prev.get("streaks"), dict) else {}
                prev_streaks = prev_streaks if isinstance(prev_streaks, dict) else {}

                def _inc(key: str, cond: bool) -> int:
                    try:
                        prev_v = int(prev_streaks.get(key, 0) or 0)
                    except Exception:
                        prev_v = 0
                    return (prev_v + 1) if cond else 0

                success = bool(result.get("success", False))
                err = str(result.get("error") or "")
                insufficient = (not success) and (err == "insufficient_metrics")
                eval_failed = (not success) and (not insufficient)
                offline_fallback = bool(result.get("offline_fallback", False))

                streaks = {
                    "insufficient_metrics_streak": _inc("insufficient_metrics_streak", insufficient),
                    "eval_failure_streak": _inc("eval_failure_streak", eval_failed),
                    "offline_fallback_streak": _inc("offline_fallback_streak", offline_fallback),
                }
                task.metadata["moe_canary_streaks"] = streaks

                snapshot = {
                    "generated_at": datetime.datetime.now().isoformat(),
                    "trace_id": trace_id,
                    "task_id": task.task_id,
                    "result": result,
                    "streaks": streaks,
                }
                with open(last_path, "w", encoding="utf-8") as f:
                    json.dump(snapshot, f, ensure_ascii=False, indent=2)
            except Exception as exc:  # pragma: no cover - 观测增强兜底
                logger.warning(
                    "[%s] 写入 MoE Canary 快照失败: %s",
                    trace_id,
                    exc,
                    exc_info=True,
                )

            # 告警中心指标写入（best-effort，不影响主线）
            try:
                from zservices.governance.moe_governance_alerting import (
                    record_moe_canary_governance_metrics,
                )
                from zservices.monitoring.performance_monitor_runtime import get_performance_monitor

                monitor = get_performance_monitor()
                record_moe_canary_governance_metrics(
                    monitor,
                    rollback_applied=rollback_applied,
                    streaks=streaks,
                    tags={
                        "trainer_type": str(task.metadata.get("trainer_type") or "MoESelector"),
                        "task_id": str(task.task_id),
                    },
                )
            except Exception as exc:  # pragma: no cover - 防御性兜底
                logger.debug("[%s] MoE Canary 告警指标写入失败（忽略）: %s", trace_id, exc)

            # 守护任务：insufficient_metrics 不视为失败（避免无意义重试风暴）
            if not bool(result.get("success", False)) and str(result.get("error")) == "insufficient_metrics":
                logger.info("[%s] MoE Canary: 指标不足，跳过本轮评估（非失败）", trace_id)
                return True

            # 其他可解释失败：也不抛异常，保留一次记录让 UI/日志可见
            if not bool(result.get("success", False)):
                logger.warning(
                    "[%s] MoE Canary 执行失败（非致命）：%s",
                    trace_id,
                    result.get("error"),
                )
                return True

            logger.info(
                "[%s] MoE Canary 完成: source=%s decision=%s applied=%s rollback_to=%s",
                trace_id,
                result.get("evaluation_source"),
                result.get("decision"),
                result.get("applied"),
                result.get("rollback_to"),
            )
            return True
        except Exception as exc:  # pragma: no cover - 防御性兜底
            logger.error("[%s] MoE Canary 治理任务失败: %s", trace_id, exc, exc_info=True)
            task.error_message = str(exc)
            return False

    def _execute_fundamental_analysis(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行基本面分析任务。

        当前版本：
        - 通过 StockPoolManager 获取股票池；
        - 使用 FundamentalAnalyzer 对部分股票进行综合基本面评分；
        - 将评分摘要写入 task.metadata['fundamental_summary']。
        """
        try:
            from trad_data.stock_pool_factory import StockPoolManagerFactory
            from strategies.fundamental_analyzer import FundamentalAnalyzer
            from zservices.trading.candidate_generation_service import (
                generate_candidates_by_trader,
            )
            from share.contracts.candidate_generation_contracts import (
                CandidateGenerationRequest,
            )

            logger.info(f"[{trace_id}] 开始基本面分析任务...")

            # 获取股票池（与股票池更新步骤使用相同的 SSOT）
            factory = StockPoolManagerFactory.get_instance()
            spm = factory.get_stock_pool_manager(config_manager=None)

            if not spm.is_initialized:
                spm.initialize()

            # 股票池：统一使用核心 Universe（V1 单一策略）
            stock_pool = spm.get_stock_pool()

            if stock_pool is None or stock_pool.empty:
                msg = "股票池为空，无法执行基本面分析"
                task.error_message = msg
                logger.error(f"[{trace_id}] {msg}")
                return False

            # 控制单次分析的股票数量，避免过长运行时间
            max_symbols = int(
                task.metadata.get("max_fundamental_symbols", DEFAULT_MAX_FUNDAMENTAL_SYMBOLS)
            )
            top_n = int(task.metadata.get("top_n", DEFAULT_TOP_N_SELECTIONS))

            # 提取股票代码列表（列名 symbol 为主，回退到索引）。
            #
            # 业务语义（关键）：
            # - fundamental_analysis 是“高成本步骤”，因此需要先做候选预收敛（从 4000+ 缩到 200 左右）；
            # - 若直接取 symbols[:max_symbols]，会退化为“按 CSV/字母序随缘挑前 200”，不具业务意义；
            # - 这里使用本地可得、覆盖最稳定的 V1 指标（成交额/流通市值）构造一个确定性的候选排序，
            #   让进入基本面分析的 200 只更接近“可交易且更有代表性”的集合。
            symbols: list[str]
            candidate_score_by_symbol: dict[str, float | None] = {}
            try:
                pool_symbols = (
                    stock_pool["symbol"].astype(str).tolist()
                    if "symbol" in stock_pool.columns
                    else [str(s) for s in list(stock_pool.index)]
                )
                cg_req = CandidateGenerationRequest(
                    as_of_date=datetime.date.today().isoformat(),
                    universe_symbols=pool_symbols,
                    trader_types=["stable"],
                    max_candidates_by_trader={"stable": int(max_symbols)},
                    market_env=None,
                    trace_id=trace_id,
                )
                cg_res = generate_candidates_by_trader(cg_req, stock_pool=stock_pool)
                symbols = cg_res.candidate_symbols_by_trader.get("stable") or pool_symbols
                stable_scores = cg_res.candidate_scores_by_trader.get("stable") or []
                for item in stable_scores:
                    sym = item.get("symbol")
                    score = item.get("score")
                    if sym and score is not None:
                        try:
                            candidate_score_by_symbol[str(sym)] = float(score)
                        except Exception:
                            candidate_score_by_symbol[str(sym)] = None
            except Exception as exc:  # pragma: no cover - 防御性兜底
                logger.warning(
                    "[%s] CandidateGeneration 失败，将回退为 symbol 排序: %s",
                    trace_id,
                    exc,
                )
                if "symbol" in stock_pool.columns:
                    symbols = stock_pool["symbol"].astype(str).sort_values().tolist()
                else:
                    symbols = [str(s) for s in list(stock_pool.index)]

            if not symbols:
                msg = "股票池中无可用股票代码，无法执行基本面分析"
                task.error_message = msg
                logger.error(f"[{trace_id}] {msg}")
                return False

            analyzer = FundamentalAnalyzer()

            summary: dict[str, dict[str, object]] = {}
            analyzed = 0

            selected_for_analysis = symbols[:max_symbols]
            for symbol in selected_for_analysis:
                candidate_score = candidate_score_by_symbol.get(str(symbol))
                try:
                    result = analyzer.comprehensive_analysis(symbol)
                except Exception as e:  # pragma: no cover - 保留兜底
                    logger.warning(
                        f"[{trace_id}] 基本面分析失败: {symbol}, 错误: {e}",
                        exc_info=True,
                    )
                    summary[str(symbol)] = {
                        "score": None,
                        "rating": None,
                        "candidate_score": candidate_score,
                        "error": str(e),
                    }
                    continue

                if not isinstance(result, dict) or result.get("error"):
                    summary[str(symbol)] = {
                        "score": None,
                        "rating": None,
                        "candidate_score": candidate_score,
                        "error": result.get("error") if isinstance(result, dict) else "invalid_result",
                    }
                    continue

                score = result.get("comprehensive_score")
                rating = result.get("rating")
                summary[str(symbol)] = {
                    "score": score,
                    "rating": rating,
                    "candidate_score": candidate_score,
                }
                analyzed += 1

            # 基于基本面综合评分排序，供后续任务复用（候选预收敛）
            ranked_items = sorted(
                summary.items(),
                key=lambda kv: (
                    1 if kv[1].get("score") is not None else 0,
                    (kv[1].get("score") or 0),
                    (kv[1].get("candidate_score") or 0),
                ),
                reverse=True,
            )
            # Top-N 概要：保持原行为，避免在 metadata 中存放过大结构
            top_items = ranked_items[:top_n]

            task.metadata["fundamental_summary"] = {
                "workflow_id": task.metadata.get("workflow_id"),
                "universe_size": len(symbols),
                "candidate_selection": {
                    "method": "candidate_generation_service",
                    "max_fundamental_symbols": max_symbols,
                    "selected_universe_size": len(selected_for_analysis),
                    "score_formula": "cg_v1: stable = log1p(avg_amount_wanyuan)*0.7 + log1p(float_mv_yi)*0.3",
                },
                "analyzed_count": analyzed,
                "top_symbols": [
                    {
                        "symbol": sym,
                        "score": info.get("score"),
                        "rating": info.get("rating"),
                    }
                    for sym, info in top_items
                ],
                # ranked_symbols：提供给后续 stock_selection / 计划等步骤做候选预收敛，
                # 默认规模受 max_fundamental_symbols 限制（defaults.py: 200）。
                "ranked_symbols": [
                    {
                        "symbol": sym,
                        "score": info.get("score"),
                        "rating": info.get("rating"),
                        "candidate_score": info.get("candidate_score"),
                        "error": info.get("error"),
                        "rank": idx,
                    }
                    for idx, (sym, info) in enumerate(ranked_items, start=1)
                ],
            }

            logger.info(
                f"[{trace_id}] 基本面分析完成: 总股票数={len(symbols)}, 已分析={analyzed}, "
                f"Top{top_n} 已写入 metadata"
            )
            return True

        except Exception as e:  # pragma: no cover
            logger.error(f"[{trace_id}] 基本面分析任务执行失败: {e}", exc_info=True)
            task.error_message = str(e)
            return False

    def _execute_opponent_analysis(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行对手盘分析任务。

        当前版本：
        - 通过 OpponentValidatorService 执行一次“周度验证”，
          生成准确率等统计信息；
        - 结果写入 task.metadata['opponent_validation']。
        """
        try:
            from zservices.jobs.opponent_validator_service import get_validator_service

            logger.info(f"[{trace_id}] 开始对手盘分析/验证任务...")

            service = get_validator_service(
                validation_window=int(task.metadata.get("validation_window", 3))
            )
            summary = service.run_weekly_validation(trace_id=trace_id)

            task.metadata["opponent_validation"] = summary

            if summary.get("status") == "success":
                logger.info(
                    f"[{trace_id}] 对手盘验证完成: "
                    f"total={summary.get('total_predictions')}, "
                    f"accuracy={summary.get('overall_accuracy')}"
                )
                return True

            error_msg = summary.get("error", "OpponentAnalyzer 验证失败")

            task.error_message = error_msg
            logger.error(f"[{trace_id}] 对手盘验证返回错误状态: {error_msg}")
            return False

        except Exception as e:  # pragma: no cover
            error_msg = str(e)
            logger.error(f"[{trace_id}] 对手盘分析任务执行失败: {error_msg}", exc_info=True)

            task.error_message = error_msg
            return False

    def _execute_stock_selection(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行智能选股任务（每日工作流中唯一的生产选股调度入口）。

        当前版本：
        - 通过选股服务组件构造 StockSelectionRequest（基于股票池 SSOT）；
        - 使用 StockSelector.select_with_contract 执行选股；
        - 将选股结果摘要写入 task.metadata['stock_selection']。

        生产约束（见 fix-shuli-11）：
        - 本方法只允许通过 StockPoolManager → UnifiedSymbolService → StockSelectionService
          获取股票 universe，不得在此处手写 symbol 列表或绕过选股官；
        - 如需在特定任务中覆盖 universe，必须通过上游配置/contract 显式传入。
        """
        try:
            from datetime import datetime as _dt

            import pandas as pd

            from config import get_config
            from strategies.stock_selector_moe import create_stock_selector
            from zinfra.persistence.unified_data_manager_factory import (
                get_unified_data_manager_factory,
            )
            from zservices.trading.candidate_generation_service import (
                generate_candidates_by_trader,
                write_candidate_generation_snapshot,
            )
            from zservices.trading.candidate_generation_config_registry import (
                get_candidate_generation_config_registry,
                load_effective_candidate_generation_config,
            )
            from zservices.trading.stock_selection_service import (
                build_stock_selection_request,
                run_stock_selection,
            )

            logger.info(f"[{trace_id}] 开始智能选股任务...")

            cfg = get_config()
            selector_cfg = cfg.get("stock_selector", {}) if isinstance(cfg, dict) else {}
            selector_version_id: str | None = None

            # 如配置版本注册表中存在“当前生产版本”，在基础配置上叠加该版本配置。
            try:
                from zservices.trading.stock_selector_config_registry import (
                    load_effective_stock_selector_config,
                )

                selector_cfg, selector_version_id = load_effective_stock_selector_config(
                    selector_cfg,
                    env_tag=task.metadata.get("stock_selector_env_tag"),
                )
                if selector_version_id:
                    task.metadata.setdefault("stock_selector_config", {})
                    task.metadata["stock_selector_config"]["version_id"] = selector_version_id
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "[%s] 加载 StockSelector 配置版本失败，将继续使用基础配置: %s",
                    trace_id,
                    exc,
                )

            # 构造 StockSelector，优先注入统一数据管理器以便技术指标计算
            data_manager_factory = get_unified_data_manager_factory()
            data_manager = data_manager_factory.get_instance(source="local")
            selector = create_stock_selector(selector_cfg, data_manager=data_manager)

            # 构造选股请求：日期取当前日期（允许上游覆盖），universe 默认来自股票池 SSOT
            as_of_date = task.metadata.get("as_of_date") or _dt.now().strftime("%Y-%m-%d")
            risk_profile = task.metadata.get("risk_profile", "neutral")

            # 多 Trader 支持：若未提供 trader_types，则保持旧行为只跑单个 trader_type（默认 stable）
            trader_types: list[str] | None = task.metadata.get("trader_types")
            if trader_types:
                normalized_trader_types = [str(t).lower() for t in trader_types if str(t).strip()]
            else:
                normalized_trader_types = [str(task.metadata.get("trader_type", "stable")).lower()]

            # primary_trader_type：用于保持旧的 stock_selection 元数据结构与下游兼容
            primary_trader_type = "stable" if "stable" in normalized_trader_types else normalized_trader_types[0]

            # 先构造一次“默认请求”以获取 SSOT universe（用于 fallback / 交集约束）
            base_request = build_stock_selection_request(
                trader_type=primary_trader_type,
                as_of_date=as_of_date,
                risk_profile=risk_profile,
                market_context=None,
                symbol_config=None,
                universe=None,
                trace_id=trace_id,
            )

            if not base_request.universe:
                msg = "选股请求的股票池为空，无法执行智能选股"
                task.error_message = msg
                logger.error(f"[{trace_id}] {msg}")
                return False

            universe_source = "ssot"
            universe = list(base_request.universe)

            # Layer-1：候选预收敛（Candidate Generation，按 trader_type 产出候选集合）
            candidate_universe_by_trader: dict[str, list[str]] | None = None
            candidate_generation_result: dict[str, Any] | None = None
            candidate_generation_version_id: str | None = None
            challenger_candidate_universe_by_trader: dict[str, list[str]] | None = None
            challenger_candidate_generation_result: dict[str, Any] | None = None
            challenger_candidate_generation_version_id: str | None = None
            try:
                from trad_data.stock_pool_factory import StockPoolManagerFactory
                from share.contracts.candidate_generation_contracts import CandidateGenerationRequest

                factory = StockPoolManagerFactory.get_instance()
                spm = factory.get_stock_pool_manager(config_manager=None)
                if not spm.is_initialized:
                    spm.initialize()
                stock_pool = spm.get_stock_pool()

                env_tag = task.metadata.get("stock_selector_env_tag") or "global"
                cg_registry = get_candidate_generation_config_registry(bootstrap=True)
                cg_registry.ensure_bootstrap_defaults(env_tag=str(env_tag))
                cg_cfg, cg_version_id = load_effective_candidate_generation_config({}, env_tag=str(env_tag))
                if cg_version_id:
                    cg_cfg = dict(cg_cfg)
                    cg_cfg["config_version_id"] = cg_version_id
                    candidate_generation_version_id = str(cg_version_id)

                max_candidates_by_trader = task.metadata.get("max_candidates_by_trader")
                if not isinstance(max_candidates_by_trader, dict):
                    max_candidates_by_trader = {}
                default_max = int(task.metadata.get("max_candidate_symbols", 200) or 200)
                max_candidates_by_trader.setdefault("stable", default_max)
                max_candidates_by_trader.setdefault("trend", default_max)
                max_candidates_by_trader.setdefault("opportunistic", default_max)
                max_candidates_by_trader.setdefault("explorer", max(default_max, 450))

                cg_req = CandidateGenerationRequest(
                    as_of_date=as_of_date,
                    universe_symbols=universe,
                    trader_types=normalized_trader_types,
                    max_candidates_by_trader={str(k).lower(): int(v) for k, v in max_candidates_by_trader.items()},
                    market_env=None,
                    trace_id=trace_id,
                )
                cg_res = generate_candidates_by_trader(cg_req, stock_pool=stock_pool, config=cg_cfg)
                candidate_universe_by_trader = cg_res.candidate_symbols_by_trader
                candidate_generation_result = cg_res.to_dict()

                if candidate_universe_by_trader:
                    universe_source = "candidate_generation"

                    runtime_dir = os.path.join(self.config.history_dir, "..", "..", "runtime_data")
                    os.makedirs(runtime_dir, exist_ok=True)
                    cg_path = os.path.join(runtime_dir, "candidate_symbols_by_trader.json")
                    write_candidate_generation_snapshot(cg_res, cg_path)
                    history_dir = os.path.join(runtime_dir, "candidate_history")
                    os.makedirs(history_dir, exist_ok=True)
                    dated = os.path.join(history_dir, f"{as_of_date}_candidate_symbols_by_trader.json")
                    write_candidate_generation_snapshot(cg_res, dated)
                    if candidate_generation_version_id:
                        versioned = os.path.join(
                            history_dir,
                            f"{as_of_date}_candidate_symbols_by_trader__{candidate_generation_version_id}.json",
                        )
                        write_candidate_generation_snapshot(cg_res, versioned)

                # shadow challenger：生成 challenger 候选（不影响生产选股，只落盘对比）
                challenger = cg_registry.get_challenger(str(env_tag))
                if challenger and isinstance(challenger.get("config"), dict):
                    challenger_cfg = dict(challenger["config"])
                    challenger_candidate_generation_version_id = str(challenger.get("version_id"))
                    challenger_cfg["config_version_id"] = challenger_candidate_generation_version_id
                    challenger_req = CandidateGenerationRequest(
                        as_of_date=as_of_date,
                        universe_symbols=universe,
                        trader_types=normalized_trader_types,
                        max_candidates_by_trader={str(k).lower(): int(v) for k, v in max_candidates_by_trader.items()},
                        market_env=None,
                        trace_id=trace_id,
                    )
                    challenger_res = generate_candidates_by_trader(
                        challenger_req,
                        stock_pool=stock_pool,
                        config=challenger_cfg,
                    )
                    challenger_candidate_universe_by_trader = challenger_res.candidate_symbols_by_trader
                    challenger_candidate_generation_result = challenger_res.to_dict()
                    if challenger_candidate_universe_by_trader:
                        runtime_dir = os.path.join(self.config.history_dir, "..", "..", "runtime_data")
                        os.makedirs(runtime_dir, exist_ok=True)
                        shadow_dir = os.path.join(runtime_dir, "candidate_shadow")
                        os.makedirs(shadow_dir, exist_ok=True)
                        shadow_path = os.path.join(shadow_dir, "candidate_symbols_by_trader.json")
                        write_candidate_generation_snapshot(challenger_res, shadow_path)
                        history_dir = os.path.join(runtime_dir, "candidate_history")
                        os.makedirs(history_dir, exist_ok=True)
                        dated_shadow = os.path.join(
                            history_dir,
                            f"{as_of_date}_candidate_symbols_by_trader__shadow_{challenger_candidate_generation_version_id}.json",
                        )
                        write_candidate_generation_snapshot(challenger_res, dated_shadow)
            except Exception as exc:  # pragma: no cover - 观测增强兜底
                logger.warning(
                    "[%s] CandidateGeneration 失败，将回退到原有候选预收敛逻辑: %s",
                    trace_id,
                    exc,
                    exc_info=True,
                )

            # 候选预收敛（可选）：若同一 workflow 已执行 fundamental_analysis，则优先使用其 ranked_symbols
            workflow_id = task.metadata.get("workflow_id")
            candidate_symbols: list[str] = []
            if workflow_id:
                try:
                    for completed_task in self.completed_tasks.values():
                        if completed_task.task_type != DataUpdateTaskType.FUNDAMENTAL_ANALYSIS:
                            continue
                        if completed_task.metadata.get("workflow_id") != workflow_id:
                            continue
                        summary = completed_task.metadata.get("fundamental_summary", {}) or {}
                        ranked = summary.get("ranked_symbols") or []
                        for item in ranked:
                            sym = item.get("symbol")
                            if sym:
                                candidate_symbols.append(str(sym))
                        break
                except Exception as exc:  # pragma: no cover - 防御性兜底
                    logger.warning(
                        "[%s] 读取 fundamental_summary.ranked_symbols 失败，将回退到 SSOT universe: %s",
                        trace_id,
                        exc,
                    )

            if candidate_symbols:
                # 交集约束：确保候选必须属于当前 SSOT universe
                base_set = set(universe)
                candidate_symbols = [s for s in candidate_symbols if s in base_set]
                max_candidates = int(task.metadata.get("max_candidate_symbols", 200) or 200)
                # 仅在未启用 CandidateGeneration 的情况下使用 fundamental_ranked
                if not candidate_universe_by_trader:
                    universe = candidate_symbols[: max(0, max_candidates)]
                    if universe:
                        universe_source = "fundamental_ranked"

            if not universe:
                # 理论上不应发生（base_request.universe 非空），但防御性兜底
                universe = list(base_request.universe)
                universe_source = "ssot_fallback"

            # market_data 加载 universe：若按 trader_type 生成候选，则使用其并集，避免重复加载
            market_data_universe = universe
            if candidate_universe_by_trader:
                ordered = ["stable", "trend", "opportunistic", "explorer"]
                all_syms: list[str] = []
                for k in ordered:
                    all_syms.extend(candidate_universe_by_trader.get(k) or [])
                for k in sorted([x for x in candidate_universe_by_trader.keys() if x not in ordered]):
                    all_syms.extend(candidate_universe_by_trader.get(k) or [])
                if challenger_candidate_universe_by_trader:
                    for k in ordered:
                        all_syms.extend(challenger_candidate_universe_by_trader.get(k) or [])
                    for k in sorted(
                        [x for x in challenger_candidate_universe_by_trader.keys() if x not in ordered],
                    ):
                        all_syms.extend(challenger_candidate_universe_by_trader.get(k) or [])
                seen: set[str] = set()
                dedup: list[str] = []
                for s in all_syms:
                    if s in seen:
                        continue
                    seen.add(s)
                    dedup.append(s)
                if dedup:
                    market_data_universe = dedup

            # 基于统一数据管理器 + universe 加载真实行情快照
            try:
                market_data = load_equity_market_snapshot(
                    as_of_date=as_of_date,
                    universe=market_data_universe,
                    data_manager=data_manager,
                )
            except Exception as exc:  # noqa: BLE001
                msg = f"加载统一行情数据失败: {exc}"
                logger.error(f"[{trace_id}] {msg}", exc_info=True)
                task.error_message = msg
                return False

            # 每个 trader_type 运行一次选股并截断到对应配额
            max_by_trader = task.metadata.get("max_selections_by_trader") or {}
            default_top_k = int(task.metadata.get("max_selections", 20) or 20)

            by_trader: dict[str, Any] = {}
            shadow_by_trader: dict[str, Any] = {}

            for tt in normalized_trader_types:
                tt_universe = universe
                tt_universe_source = universe_source
                if candidate_universe_by_trader and candidate_universe_by_trader.get(tt):
                    tt_universe = candidate_universe_by_trader[tt]
                    tt_universe_source = "candidate_generation"

                top_k = default_top_k
                if isinstance(max_by_trader, dict) and tt in max_by_trader:
                    try:
                        top_k = int(max_by_trader[tt])
                    except Exception:  # pragma: no cover
                        top_k = default_top_k
                # explorer 默认更多：若未显式给配额，则按 60
                if tt == "explorer" and (not isinstance(max_by_trader, dict) or tt not in max_by_trader):
                    top_k = 60

                request = build_stock_selection_request(
                    trader_type=tt,
                    as_of_date=as_of_date,
                    risk_profile=risk_profile,
                    market_context=None,
                    symbol_config=None,
                    universe=tt_universe,
                    trace_id=trace_id,
                )

                result = run_stock_selection(selector, request, market_data)

                selected = result.selected_symbols[: max(0, top_k)]
                scores = result.scores[: len(selected)] if result.scores else []

                by_trader[tt] = {
                    "trader_type": tt,
                    "universe_size": len(tt_universe),
                    "universe_source": tt_universe_source,
                    "selection_count": len(selected),
                    "selected_symbols": selected,
                    "scores": scores,
                    "used_moe": bool(result.used_moe),
                    "trace_id": result.trace_id,
                }

                # shadow：同一 selector、同一 market_data，但 universe 换成 challenger 候选集合
                if challenger_candidate_universe_by_trader and challenger_candidate_universe_by_trader.get(tt):
                    shadow_universe = challenger_candidate_universe_by_trader.get(tt) or []
                    shadow_req = build_stock_selection_request(
                        trader_type=tt,
                        as_of_date=as_of_date,
                        risk_profile=risk_profile,
                        market_context=None,
                        symbol_config=None,
                        universe=shadow_universe,
                        trace_id=trace_id,
                    )
                    shadow_res = run_stock_selection(selector, shadow_req, market_data)
                    shadow_top_k = top_k
                    shadow_selected = shadow_res.selected_symbols[: max(0, shadow_top_k)]
                    shadow_scores = shadow_res.scores[: len(shadow_selected)] if shadow_res.scores else []
                    shadow_by_trader[tt] = {
                        "trader_type": tt,
                        "universe_size": len(shadow_universe),
                        "universe_source": "candidate_generation_shadow",
                        "selection_count": len(shadow_selected),
                        "selected_symbols": shadow_selected,
                        "scores": shadow_scores,
                        "used_moe": bool(shadow_res.used_moe),
                        "trace_id": shadow_res.trace_id,
                    }

            primary = by_trader.get(primary_trader_type) or next(iter(by_trader.values()))

            task.metadata["stock_selection"] = {
                "workflow_id": task.metadata.get("workflow_id"),
                "trader_type": primary.get("trader_type"),
                "universe_size": int(primary.get("universe_size", 0) or 0),
                "universe_source": universe_source,
                "selection_count": primary.get("selection_count", 0),
                "selected_symbols": primary.get("selected_symbols", []),
                "scores": primary.get("scores", []),
                "used_moe": primary.get("used_moe", False),
                "trace_id": primary.get("trace_id"),
            }

            task.metadata["stock_selection_by_trader"] = by_trader
            if candidate_generation_result:
                task.metadata["candidate_generation"] = candidate_generation_result
            if shadow_by_trader and challenger_candidate_generation_result:
                task.metadata["candidate_generation_shadow"] = challenger_candidate_generation_result
                task.metadata["stock_selection_shadow_by_trader"] = shadow_by_trader

            # TradeGate：只输出“可回放的门禁决策事实”，不改变任何现有交易行为（WB-1/W10 前置）
            from zservices.trading.trade_gate_service import TradeGateService

            gate_service = TradeGateService()
            trade_gate_by_trader = {
                trader_type: gate_service.decide(
                    as_of_date=as_of_date,
                    trader_type=trader_type,
                    selected_symbols=(by_trader.get(trader_type, {}) or {}).get("selected_symbols", []),
                )
                for trader_type in normalized_trader_types
            }
            task.metadata["trade_gate"] = {
                "gate_version_id": gate_service.gate_version_id,
                "by_trader": trade_gate_by_trader,
            }

            logger.info(
                "[%s] 智能选股完成: universe_size=%d, universe_source=%s, traders=%s",
                trace_id,
                int(primary.get("universe_size", 0) or 0),
                universe_source,
                ",".join(normalized_trader_types),
            )

            # 记录选股器性能统计的快照，供 System Introspection 消费
            try:
                report = selector.get_performance_report()
                status_snapshot = {
                    "as_of_date": as_of_date,
                    "env_tag": task.metadata.get("stock_selector_env_tag") or "global",
                    "selector_version_id": selector_version_id,
                    "moe_enabled": bool(report.get("moe_enabled", False)),
                    "performance_stats": report.get("performance_stats", {}),
                }
                runtime_dir = os.path.join(self.config.history_dir, "..", "..", "runtime_data")
                os.makedirs(runtime_dir, exist_ok=True)
                status_path = os.path.join(runtime_dir, "stock_selector_status.json")
                with open(status_path, "w", encoding="utf-8") as f:
                    json.dump(status_snapshot, f, ensure_ascii=False, indent=2)

                selection_path = os.path.join(runtime_dir, "stock_selection_by_trader.json")
                selection_payload = {
                    "as_of_date": as_of_date,
                    "universe_source": universe_source,
                    "candidate_generation_version_id": candidate_generation_version_id,
                    "stock_selector_version_id": selector_version_id,
                    "stock_selection_by_trader": by_trader,
                    "trade_gate": task.metadata.get("trade_gate"),
                    "trace_id": trace_id,
                }

                snapshot_paths = self._persist_stock_selection_snapshot(
                    runtime_dir=Path(runtime_dir),
                    as_of_date=as_of_date,
                    payload=selection_payload,
                )
                task.metadata["stock_selection_snapshot_paths"] = snapshot_paths

                # 选股事实沉淀（SP-07）：按日期落盘，供后续“未来收益/归因/门禁”回放与训练使用。
                #
                # 说明：
                # - runtime_data/stock_selection_by_trader.json 是“最新快照”（会被覆盖）；
                # - 此处额外写入按日期的历史文件，保证未来可计算 t+1/5/20 的收益反馈；
                # - 不改变生产决策语义，仅增加可观测与可回溯能力。
                if shadow_by_trader:
                    shadow_payload = {
                        "as_of_date": as_of_date,
                        "universe_source": "candidate_generation_shadow",
                        "candidate_generation_version_id": challenger_candidate_generation_version_id,
                        "stock_selector_version_id": selector_version_id,
                        "stock_selection_by_trader": shadow_by_trader,
                        "trace_id": trace_id,
                    }
                    shadow_runtime_dir = os.path.join(runtime_dir, "stock_selection_shadow_history")
                    os.makedirs(shadow_runtime_dir, exist_ok=True)
                    shadow_path = os.path.join(shadow_runtime_dir, f"{as_of_date}_stock_selection_by_trader.json")
                    with open(shadow_path, "w", encoding="utf-8") as f:
                        json.dump(shadow_payload, f, ensure_ascii=False, indent=2)
            except Exception as exc:  # pragma: no cover - 观测增强兜底
                logger.warning(f"[{trace_id}] 写入 StockSelector 状态快照失败: {exc}", exc_info=True)

            return True

        except Exception as e:  # pragma: no cover
            logger.error(f"[{trace_id}] 智能选股任务执行失败: {e}", exc_info=True)
            task.error_message = str(e)
            return False

    @staticmethod
    def _json_safe(value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, (str, int, bool)):
            return value
        if isinstance(value, float):
            return value if math.isfinite(value) else None
        if isinstance(value, datetime.datetime):
            return value.isoformat()
        if isinstance(value, datetime.date):
            return value.isoformat()
        if isinstance(value, Path):
            return str(value).replace("\\", "/")
        if hasattr(value, "value"):
            try:
                return DataUpdateScheduler._json_safe(value.value)
            except Exception:
                return str(value)
        if isinstance(value, dict):
            return {str(k): DataUpdateScheduler._json_safe(v) for k, v in value.items()}
        if isinstance(value, (list, tuple, set)):
            return [DataUpdateScheduler._json_safe(v) for v in value]
        return str(value)

    @staticmethod
    def _write_json(path: Path, payload: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)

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
        runtime_history = runtime_dir / "stock_selection_history" / f"{as_of_date}_stock_selection_by_trader.json"

        # cache/runtime_data 与 runtime_data 并行双写，便于容器挂载/只读场景回放兜底
        cache_runtime_dir = runtime_dir.parent / "cache" / "runtime_data"
        cache_latest = cache_runtime_dir / "stock_selection_by_trader.json"
        cache_history = cache_runtime_dir / "stock_selection_history" / f"{as_of_date}_stock_selection_by_trader.json"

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

            selection_meta = task.metadata.get("stock_selection", {}) or {}
            selection_by_trader = task.metadata.get("stock_selection_by_trader") or {}

            # daily_workflow 场景：下游任务不会自动继承上游 metadata，因此需要从已完成任务中读取选股结果。
            if not selection_meta and not selection_by_trader:
                workflow_id = task.metadata.get("workflow_id")
                if workflow_id:
                    for completed_task in self.completed_tasks.values():
                        if getattr(completed_task, "task_type", None) != DataUpdateTaskType.STOCK_SELECTION:
                            continue
                        completed_meta = getattr(completed_task, "metadata", {}) or {}
                        if completed_meta.get("workflow_id") != workflow_id:
                            continue
                        selection_meta = completed_meta.get("stock_selection", {}) or {}
                        selection_by_trader = completed_meta.get("stock_selection_by_trader") or {}
                        break

            def _dedup_keep_order(items: list[str]) -> list[str]:
                seen: set[str] = set()
                result: list[str] = []
                for item in items:
                    if item in seen:
                        continue
                    seen.add(item)
                    result.append(item)
                return result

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
                ordered_traders = [
                    t for t in preferred_order if t in symbols_by_trader
                ] + sorted([t for t in symbols_by_trader.keys() if t not in preferred_order])
                aggregated_symbols: list[str] = []
                for tr_type in ordered_traders:
                    aggregated_symbols.extend(symbols_by_trader[tr_type])
                selected_symbols = _dedup_keep_order(aggregated_symbols)
            else:
                selected_symbols = selection_meta.get("selected_symbols") or []

            if not selected_symbols:
                msg = "无可用选股结果，拒绝继续生成信号（生产链路必须 fail-fast）"
                logger.error(f"[{trace_id}] {msg}")
                task.error_message = "no_selected_symbols"
                task.metadata["signal_generation"] = {"generated": False, "reason": "no_selected_symbols"}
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
                from zservices.monitoring.module_health_service import (  # noqa: WPS433
                    get_opponent_analyzer_health,
                )
                from zservices.monitoring.opponent_health_utils import (  # noqa: WPS433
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

            def _write_signal_files(df, filename_base: str) -> tuple[str, str | None]:
                output_path = os.path.join(output_dir, f"{filename_base}.csv")
                df.to_csv(output_path, index=False, encoding="utf-8")

                governed_output_path: str | None = None
                if gov_grade is not None and gov_cap is not None and "position_size" in df.columns:
                    governed_df = df.copy()
                    governed_df["position_size_governed"] = governed_df["position_size"] * gov_cap
                    governed_output_path = os.path.join(output_dir, f"{filename_base}_governed.csv")
                    governed_df.to_csv(governed_output_path, index=False, encoding="utf-8")
                return output_path, governed_output_path

            # 1) 兼容旧路径：写入聚合信号文件（默认消费者继续读取该文件）
            output_path, governed_output_path = _write_signal_files(signals_df, base_name)

            # 2) 新路径：按 Trader 拆分输出（让 explorer 也能进入生产信号链路）
            signal_by_trader: dict[str, Any] = {}
            if symbols_by_trader:
                for tr_type, symbols in symbols_by_trader.items():
                    if not symbols:
                        continue
                    df = generator.generate_signals(symbols, analysis_date=as_of_date)
                    if df.empty:
                        continue
                    per_path, per_governed = _write_signal_files(df, f"{base_name}_{tr_type}")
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
        """执行 Trader 计划导出任务。

        当前版本实现:
        - 调用统一入口 `generate_trading_plan_for_date` 生成/更新当日计划文件;
        - 从标准路径加载 full_plan, 按 Trader 类型和操作类型做简单聚合;
        - 输出 CSV 汇总报表, 并在 metadata 中记录摘要信息。

        注意:
        - 不在此处直接调用 PaperTradingVenue 或下单逻辑;
        - 仅消费计划文件, 由上游 RL/Trader/选股主线逻辑负责保证计划质量;
        - 不在本任务中自行做选股或再造一套 Trader 决策逻辑, 避免在 TP-2/TP-3 层
          形成第二条“隐形选股/决策主线”。
        """
        try:
            import csv

            from scripts.ai.generate_trading_plan_from_trader import (
                generate_trading_plan_for_date,
            )

            logger.info(f"[{trace_id}] 开始 Trader 计划导出任务...")

            as_of_date: str = task.metadata.get("as_of_date") or datetime.date.today().isoformat()
            trader_types: list[str] | None = task.metadata.get("trader_types")
            generation_cfg: dict[str, Any] = task.metadata.get("plan_generation") or {}
            mode = generation_cfg.get("mode", "generate_if_missing")

            output_root = task.metadata.get("plan_output_root", DEFAULT_TRADER_PLAN_ROOT)
            plan_dir = os.path.join(output_root, as_of_date)
            os.makedirs(plan_dir, exist_ok=True)

            # 尝试基于同一工作流中的智能选股结果构造统一候选池（仅作为 TP-2 的只读约束输入）。
            # 说明：
            # - 若当前 DataUpdateScheduler 实例中存在 task_type=STOCK_SELECTION、且
            #   metadata.workflow_id 与本任务一致的已完成任务，则优先使用其中的
            #   stock_selection.selected_symbols 作为 candidate_symbols；
            # - 未找到或构造失败时，不传入 plan_inputs，TP-2 将保持当前行为不变。
            selected_symbols: list[str] | None = None
            selected_symbols_by_trader: dict[str, list[str]] | None = None
            workflow_id = task.metadata.get("workflow_id")
            if workflow_id:
                try:
                    for completed_task in self.completed_tasks.values():
                        if getattr(completed_task, "task_type", None) != DataUpdateTaskType.STOCK_SELECTION:
                            continue
                        completed_meta = getattr(completed_task, "metadata", {}) or {}
                        if completed_meta.get("workflow_id") != workflow_id:
                            continue
                        selection_by_trader = completed_meta.get("stock_selection_by_trader") or {}
                        if isinstance(selection_by_trader, dict) and selection_by_trader:
                            selected_symbols_by_trader = {}
                            for trader_type, payload in selection_by_trader.items():
                                if not isinstance(payload, dict):
                                    continue
                                symbols = payload.get("selected_symbols") or []
                                if isinstance(symbols, list) and symbols:
                                    selected_symbols_by_trader[str(trader_type)] = [str(sym) for sym in symbols]

                        selection_meta = completed_meta.get("stock_selection") or {}
                        symbols = selection_meta.get("selected_symbols") or []
                        if isinstance(symbols, list) and symbols:
                            selected_symbols = [str(sym) for sym in symbols]

                        if selected_symbols_by_trader or selected_symbols:
                            if selected_symbols_by_trader:
                                logger.info(
                                    "[%s] 从已完成的智能选股任务中获取到 candidate_symbols_by_trader, "
                                    "traders=%d",
                                    trace_id,
                                    len(selected_symbols_by_trader),
                                )
                            else:
                                logger.info(
                                    "[%s] 从已完成的智能选股任务中获取到 candidate_symbols, size=%d",
                                    trace_id,
                                    len(selected_symbols or []),
                                )
                            break
                except Exception as exc:  # pragma: no cover - 防御性兜底
                    logger.warning(
                        "[%s] 从已完成任务中提取选股结果失败, 将不传入 plan_inputs: %s",
                        trace_id,
                        exc,
                        exc_info=True,
                    )

            # 根据配置和 trader_types 决定需要使用的计划文件集合
            plan_files: list[str] = []

            def _plan_path_for(tr_type: str | None) -> str:
                name = f"trading_plan_{tr_type}.json" if tr_type else "trading_plan_default.json"
                return os.path.join(plan_dir, name)

            if mode == "read_only":
                # 仅消费已有文件
                if trader_types:
                    for tr_type in trader_types:
                        path = _plan_path_for(tr_type)
                        if os.path.exists(path):
                            plan_files.append(path)
                else:
                    path = _plan_path_for("default")
                    if os.path.exists(path):
                        plan_files.append(path)
            else:
                # 生成缺失文件或强制重建
                if trader_types:
                    for tr_type in trader_types:
                        path = _plan_path_for(tr_type)
                        if mode == "force_regenerate" or not os.path.exists(path):
                            logger.info(
                                f"[{trace_id}] 调用 generate_trading_plan_for_date 生成计划 "
                                f"[mode={mode}, trader_type={tr_type}, path={path}]"
                            )
                            plan_inputs = None
                            candidate_symbols = None
                            if selected_symbols_by_trader and tr_type in selected_symbols_by_trader:
                                candidate_symbols = selected_symbols_by_trader.get(tr_type)
                            elif selected_symbols:
                                candidate_symbols = selected_symbols
                            if candidate_symbols:
                                # 针对当前 trader_type 构造最小 plan_inputs 结构，只提供统一候选池约束。
                                plan_inputs = {
                                    tr_type: {
                                        "as_of_date": as_of_date,
                                        "trader_type": tr_type,
                                        "candidate_symbols": candidate_symbols,
                                    }
                                }
                            generate_trading_plan_for_date(
                                as_of_date=as_of_date,
                                trader_types=[tr_type],
                                account_config=task.metadata.get("account_config"),
                                output_dir=plan_dir,
                                plan_inputs=plan_inputs,
                            )
                        if os.path.exists(path):
                            plan_files.append(path)
                else:
                    path = _plan_path_for("default")
                    if mode == "force_regenerate" or not os.path.exists(path):
                        logger.info(
                            f"[{trace_id}] 调用 generate_trading_plan_for_date 生成计划 "
                            f"[mode={mode}, trader_type=default, path={path}]"
                        )
                        plan_inputs = None
                        candidate_symbols = selected_symbols
                        if not candidate_symbols and selected_symbols_by_trader:
                            merged: list[str] = []
                            seen: set[str] = set()
                            for symbols in selected_symbols_by_trader.values():
                                for sym in symbols:
                                    if sym in seen:
                                        continue
                                    seen.add(sym)
                                    merged.append(sym)
                            candidate_symbols = merged
                        if candidate_symbols:
                            # 默认场景：使用 key=default 的 plan_inputs，TP-2 内部会优先按当前 trader_type 查找，
                            # 若找不到则回退到 default。
                            plan_inputs = {
                                "default": {
                                    "as_of_date": as_of_date,
                                    "trader_type": "default",
                                    "candidate_symbols": candidate_symbols,
                                }
                            }
                        generate_trading_plan_for_date(
                            as_of_date=as_of_date,
                            trader_types=None,
                            account_config=task.metadata.get("account_config"),
                            output_dir=plan_dir,
                            plan_inputs=plan_inputs,
                        )
                    if os.path.exists(path):
                        plan_files.append(path)

            # 读取 full_plan 进行汇总
            if not plan_files:
                msg = f"计划文件不存在: {plan_dir} 下未找到任何 trading_plan_*.json"
                logger.error(f"[{trace_id}] {msg}")
                summary_payload = {
                    "has_plan": False,
                    "reason": "plan_file_missing",
                    "total_orders": 0,
                    "total_value": 0.0,
                    "summary_path": "",
                    "plan_files": 0,
                    "empty_plan_count": 0,
                    "error_plan_count": 0,
                    "groups": [],
                }
                task.metadata["trader_plan_summary"] = summary_payload

                # 即便没有计划文件, 也写入 runtime 快照, 方便在内省页区分“未生成 vs 生成失败”
                try:
                    runtime_dir = os.path.join(self.config.history_dir, "..", "..", "runtime_data")
                    os.makedirs(runtime_dir, exist_ok=True)
                    status_path = os.path.join(runtime_dir, "trader_plan_summary.json")
                    with open(status_path, "w", encoding="utf-8") as f:
                        json.dump(
                            {
                                "as_of_date": as_of_date,
                                "summary": summary_payload,
                            },
                            f,
                            ensure_ascii=False,
                            indent=2,
                        )
                except Exception as exc:  # pragma: no cover - 观测增强兜底
                    logger.warning(
                        "[%s] 写入 Trader 计划汇总状态快照失败: %s",
                        trace_id,
                        exc,
                        exc_info=True,
                    )
                task.error_message = f"plan_file_missing: {plan_dir}"
                return False

            all_orders: list[tuple[str, dict[str, Any], float]] = []
            total_value = 0.0
            plan_count = 0
            empty_plan_count = 0
            error_plan_count = 0
            unknown_plan_status_count = 0

            accepted_statuses = {"success", "ok", "no_signals", "risk_blocked"}
            error_statuses = {"error", "failed", "fail"}

            for path in plan_files:
                try:
                    with open(path, encoding="utf-8") as f:
                        full_plan = json.load(f)
                except Exception as e:
                    msg = f"加载计划文件失败: {path}: {e}"
                    logger.error(f"[{trace_id}] {msg}", exc_info=True)
                    task.error_message = msg
                    return False

                plan_count += 1
                meta = full_plan.get("plan_metadata") or {}
                trader_type_label = meta.get("trader_type")
                if not trader_type_label:
                    # 从文件名推断 trader_type, 例如 trading_plan_stable.json -> stable
                    filename = os.path.basename(path)
                    if filename.startswith("trading_plan_") and filename.endswith(".json"):
                        trader_type_label = filename[len("trading_plan_") : -len(".json")]
                    else:
                        trader_type_label = "default"

                plan = full_plan.get("trading_plan") or {}
                orders: list[dict[str, Any]] = plan.get("orders") or []

                # 统计计划状态：空计划与错误计划数量，便于内省与诊断
                if not orders:
                    empty_plan_count += 1
                plan_status = str(plan.get("status") or "").lower()
                if not plan_status:
                    unknown_plan_status_count += 1
                elif plan_status in error_statuses:
                    error_plan_count += 1
                elif plan_status not in accepted_statuses:
                    unknown_plan_status_count += 1

                for order in orders:
                    value = float(order.get("value", 0.0) or 0.0)
                    total_value += value
                    all_orders.append((trader_type_label, order, value))

            if error_plan_count or unknown_plan_status_count:
                msg = (
                    "plan_status_invalid: "
                    f"error_plan_count={error_plan_count}, "
                    f"unknown_plan_status_count={unknown_plan_status_count}"
                )
                logger.error(f"[{trace_id}] {msg}")
                task.error_message = msg

                # 即便失败，也尽可能输出可观测的聚合结果（便于排查“部分成功/部分失败”）。
                groups: dict[tuple[str, str], dict[str, Any]] = {}
                for trader_type_label, order, value in all_orders:
                    action = order.get("action") or getattr(
                        order.get("action_type"),
                        "value",
                        "unknown",
                    )
                    key = (trader_type_label, action)
                    grp = groups.setdefault(
                        key,
                        {
                            "trader_type": trader_type_label,
                            "action_type": action,
                            "orders_count": 0,
                            "total_value": 0.0,
                        },
                    )
                    grp["orders_count"] += 1
                    grp["total_value"] += value

                summary_payload = {
                    "has_plan": True,
                    "reason": msg,
                    "total_orders": len(all_orders),
                    "total_value": total_value,
                    "summary_path": "",
                    "plan_files": plan_count,
                    "empty_plan_count": empty_plan_count,
                    "error_plan_count": error_plan_count,
                    "unknown_plan_status_count": unknown_plan_status_count,
                    "groups": list(groups.values()),
                }
                task.metadata["trader_plan_summary"] = summary_payload

                # 失败也写入 runtime_data 快照，便于内省定位（禁止“失败但无痕”）。
                try:
                    runtime_dir = os.path.join(self.config.history_dir, "..", "..", "runtime_data")
                    os.makedirs(runtime_dir, exist_ok=True)
                    status_path = os.path.join(runtime_dir, "trader_plan_summary.json")
                    with open(status_path, "w", encoding="utf-8") as f:
                        json.dump(
                            {
                                "as_of_date": as_of_date,
                                "summary": summary_payload,
                            },
                            f,
                            ensure_ascii=False,
                            indent=2,
                        )
                except Exception as exc:  # pragma: no cover - 观测增强兜底
                    logger.warning(
                        "[%s] 写入 Trader 计划汇总状态快照失败: %s",
                        trace_id,
                        exc,
                        exc_info=True,
                    )
                return False

            if not all_orders:
                logger.info(f"[{trace_id}] 计划中无订单, 输出空汇总。")
                summary = {
                    "has_plan": True,
                    "total_orders": 0,
                    "total_value": 0.0,
                    "summary_path": "",
                    "plan_files": plan_count,
                    "empty_plan_count": empty_plan_count,
                    "error_plan_count": error_plan_count,
                    "unknown_plan_status_count": unknown_plan_status_count,
                    "groups": [],
                }
                task.metadata["trader_plan_summary"] = summary

                # 写入 runtime_data 快照, 让内省页可以看到“计划存在但为空”的状态
                try:
                    runtime_dir = os.path.join(self.config.history_dir, "..", "..", "runtime_data")
                    os.makedirs(runtime_dir, exist_ok=True)
                    status_path = os.path.join(runtime_dir, "trader_plan_summary.json")
                    with open(status_path, "w", encoding="utf-8") as f:
                        json.dump(
                            {
                                "as_of_date": as_of_date,
                                "summary": summary,
                            },
                            f,
                            ensure_ascii=False,
                            indent=2,
                        )
                except Exception as exc:  # pragma: no cover - 观测增强兜底
                    logger.warning(
                        "[%s] 写入 Trader 计划汇总状态快照失败: %s",
                        trace_id,
                        exc,
                        exc_info=True,
                    )
                return True

            # 按 trader_type + action_type 聚合
            groups: dict[tuple[str, str], dict[str, Any]] = {}
            for trader_type_label, order, value in all_orders:
                action = order.get("action") or getattr(
                    order.get("action_type"),
                    "value",
                    "unknown",
                )
                key = (trader_type_label, action)
                grp = groups.setdefault(
                    key,
                    {
                        "trader_type": trader_type_label,
                        "action_type": action,
                        "orders_count": 0,
                        "total_value": 0.0,
                    },
                )
                grp["orders_count"] += 1
                grp["total_value"] += value

            # 写入 CSV 汇总
            summary_path = os.path.join(plan_dir, "trading_plan_summary.csv")
            with open(summary_path, "w", encoding="utf-8", newline="") as csvfile:
                writer = csv.writer(csvfile)
                writer.writerow(["trader_type", "action_type", "orders_count", "total_value"])
                for grp in groups.values():
                    writer.writerow(
                        [
                            grp["trader_type"],
                            grp["action_type"],
                            grp["orders_count"],
                            f"{grp['total_value']:.2f}",
                        ]
                    )

            # total_orders 需要统计所有计划文件中的订单数量, 而不是最后一个文件的 orders 数量
            summary_payload = {
                "has_plan": True,
                "total_orders": len(all_orders),
                "total_value": total_value,
                "summary_path": summary_path,
                # 辅助诊断字段：计划文件数、其中空计划/错误计划数
                "plan_files": plan_count,
                "empty_plan_count": empty_plan_count,
                "error_plan_count": error_plan_count,
                "unknown_plan_status_count": unknown_plan_status_count,
                "groups": list(groups.values()),
            }
            task.metadata["trader_plan_summary"] = summary_payload

            # 写入 runtime_data 快照, 供 System Introspection / Overview 消费
            try:
                runtime_dir = os.path.join(self.config.history_dir, "..", "..", "runtime_data")
                os.makedirs(runtime_dir, exist_ok=True)
                status_path = os.path.join(runtime_dir, "trader_plan_summary.json")
                with open(status_path, "w", encoding="utf-8") as f:
                    json.dump(
                        {
                            "as_of_date": as_of_date,
                            "summary": summary_payload,
                        },
                        f,
                        ensure_ascii=False,
                        indent=2,
                    )
            except Exception as exc:  # pragma: no cover - 观测增强兜底
                logger.warning(
                    "[%s] 写入 Trader 计划汇总状态快照失败: %s",
                    trace_id,
                    exc,
                    exc_info=True,
                )

            logger.info(
                f"[{trace_id}] Trader 计划导出完成: orders={len(all_orders)}, "
                f"total_value={total_value:.2f}, summary={summary_path}"
            )
            return True

        except Exception as e:  # pragma: no cover - 防御性兜底
            logger.error(f"[{trace_id}] Trader 计划导出任务执行失败: {e}", exc_info=True)
            task.error_message = str(e)
            return False


__all__ = [
    "DataUpdateScheduler",
    "DataUpdateSchedulerConfig",
    "DataUpdateTask",
    "TaskPriority",
    "_DEFAULT_TASK_PARAMS",
    "_TASK_TYPE_PARAMS",
]
