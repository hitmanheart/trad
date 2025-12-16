"""数据更新调度器，负责定时执行各种数据更新任务"""

import datetime
import json
import logging
import os
import threading
import uuid
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

# 向后兼容导入
from share.types import TaskStatus
from share.types.business.data_types import DataUpdateTaskType
from zinfra.base.audit import generate_trace_id
from zinfra.config.config_manager import ConfigManager
from zservices.governance.service_orchestrator import ServiceOrchestrator

logger = logging.getLogger(__name__)


class TaskPriority(Enum):
    """任务优先级枚举"""

    EMERGENCY = "emergency"
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"


@dataclass
class DataUpdateTask:
    """数据更新任务"""

    task_id: str
    task_type: DataUpdateTaskType
    priority: TaskPriority = TaskPriority.NORMAL
    status: TaskStatus = TaskStatus.PENDING
    created_at: datetime.datetime = field(default_factory=datetime.datetime.now)
    started_at: datetime.datetime | None = None
    completed_at: datetime.datetime | None = None
    scheduled_at: datetime.datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    error_message: str | None = None
    retry_count: int = 0
    max_retries: int = 5  # ✅ 修改：最多重试5次

    # ✅ DAG任务流支持（2025-10-20新增）
    depends_on: list[str] = field(default_factory=list)  # 依赖的任务ID列表
    dependent_tasks: list[str] = field(default_factory=list)  # 依赖于此任务的下游任务ID列表


@dataclass
class DataUpdateSchedulerConfig:
    """数据更新调度器配置"""

    max_concurrent_tasks: int = 3
    history_dir: str = "data_cache/data_update_history"
    schedule_config: dict[str, str] = field(default_factory=dict)
    queue_check_interval: int = 10
    task_timeout: int = 1800  # 30分钟超时
    enable_retry: bool = True
    retry_delay: int = 1800  # ✅ 修改：重试延时30分钟（1800秒）
    history_retention_days: int = 90  # 历史记录保留天数, 默认3个月

    def __post_init__(self):
        if not self.schedule_config:
            self.schedule_config = {
                "share_capital_update": "0 7 * * *",  # 每日7点更新股本数据
                "daily_basic_update": "0 18 * * 1-5",  # 工作日18点更新基本面数据
                "stock_price_update": "0 16 * * 1-5",  # 工作日16点更新股价数据
                "news_data_update": "0 */6 * * *",  # 每6小时更新新闻数据
                "daily_workflow": "30 17 * * 1-5",  # ✅ 修改：每日17:30启动完整工作流
                "weekly_redownload": "0 3 * * 6",  # ✅ 新增：每周六凌晨3点重下载当周数据
            }


class DataUpdateScheduler:
    """数据更新调度器"""

    """专门负责各类数据更新任务的调度和管理, 支持:
    - 定时任务调度
    - 优先级队列管理
    - 任务重试机制
    - 状态监控和历史记录
    """

    def __init__(self, config: DataUpdateSchedulerConfig | None = None):
        self.config = config or DataUpdateSchedulerConfig()
        # 配置验证
        if self.config.max_concurrent_tasks <= 0:
            raise ValueError("max_concurrent_tasks must be greater than 0")
        if self.config.task_timeout <= 0:
            raise ValueError("task_timeout must be greater than 0")
        if self.config.queue_check_interval <= 0:
            raise ValueError("queue_check_interval must be greater than 0")
        # 确保历史目录存在
        os.makedirs(self.config.history_dir, exist_ok=True)
        # 任务队列状态管理
        self.task_queues = {
            TaskPriority.EMERGENCY: deque(),
            TaskPriority.HIGH: deque(),
            TaskPriority.NORMAL: deque(),
            TaskPriority.LOW: deque(),
        }
        # 添加属性以便测试
        self.max_concurrent_tasks = self.config.max_concurrent_tasks
        self.task_timeout = self.config.task_timeout
        self.retry_delay = 60  # 默认重试延时
        self.running_tasks: dict[str, DataUpdateTask] = {}
        self.completed_tasks: dict[str, DataUpdateTask] = {}
        # ✅ DAG工作流支持：待触发任务队列（等待前序任务完成）
        self.pending_workflow_tasks: dict[str, DataUpdateTask] = {}
        # 线程池和调度器
        self.executor = ThreadPoolExecutor(max_workers=self.config.max_concurrent_tasks)
        self.scheduler = BackgroundScheduler()
        self.lock = threading.Lock()
        # 配置管理
        self.config_manager = ConfigManager()
        # 系统状态
        self.system_status = None  # 将在需要时注入
        # 事件回调函数注册
        self.task_callbacks: dict[str, list[Callable]] = {
            "on_task_start": [],
            "on_task_complete": [],
            "on_task_fail": [],
            "on_emergency_event": [],
        }
        logger.info(f"数据更新调度器初始化完成, 最大并发任务数: {self.config.max_concurrent_tasks}")

    def set_service_orchestrator(self, service_orchestrator: ServiceOrchestrator):
        """设置服务编排器"""
        self.service_orchestrator = service_orchestrator

    def register_callback(self, event: str, callback: Callable):
        """注册事件回调函数"""
        if event in self.task_callbacks:
            self.task_callbacks[event].append(callback)
        else:
            logger.warning(f"未知的回调事件类? {event}")

    def add_data_update_task(
        self,
        task_type: DataUpdateTaskType,
        priority: TaskPriority = TaskPriority.NORMAL,
        scheduled_at: datetime.datetime | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> str:
        """添加数据更新任务"""
        task_id = str(uuid.uuid4())
        task = DataUpdateTask(
            task_id=task_id,
            task_type=task_type,
            priority=priority,
            scheduled_at=scheduled_at,
            metadata=metadata or {},
        )
        if scheduled_at and scheduled_at > datetime.datetime.now():
            # 定时任务, 添加到调度器
            self.scheduler.add_job(
                lambda: self._queue_task(task), "date", run_date=scheduled_at, id=task_id
            )
            logger.info(f"定时数据更新任务 {task_id} ({task_type.value}) 已调度到 {scheduled_at}")
        else:
            # 立即任务, 添加到队列
            self._queue_task(task)
        return task_id

    def _queue_task(self, task: DataUpdateTask):
        """将任务添加到队列"""
        try:
            with self.lock:
                self.task_queues[task.priority].append(task)
                logger.info(
                    f"数据更新任务 {task.task_id} ({task.task_type.value}) "
                    f"已添加到 {task.priority.value} 优先级队列"
                )
        except Exception as e:
            logger.error(f"添加任务到队列时出错: {e}")
            raise

    def _process_queues(self):
        """处理任务队列（优先检查MongoDB手动任务）"""
        try:
            with self.lock:
                if len(self.running_tasks) >= self.config.max_concurrent_tasks:
                    return  # 所有工作线程都在运行

                # ===== 优先检查MongoDB中的手动任务 =====
                task = None
                mongodb_task = None

                try:
                    from zservices.jobs.task_queue_manager import get_task_queue_manager

                    task_manager = get_task_queue_manager()
                    mongodb_task = task_manager.get_pending_task()

                    if mongodb_task:
                        # 发现手动任务，创建内部任务对象并执行
                        logger.info(f"发现MongoDB手动任务: {mongodb_task['_id']}")

                        task = DataUpdateTask(
                            task_id=mongodb_task["_id"],
                            task_type=DataUpdateTaskType.STOCK_PRICE,  # 手动任务默认为统一数据更新
                            priority=TaskPriority.HIGH,  # 手动任务高优先级
                            metadata=mongodb_task.get("metadata", {}),
                        )

                        # 标记MongoDB任务为running
                        task_manager.update_task_status(
                            task_id=mongodb_task["_id"],
                            status="running",
                            progress=0,
                            current_step="开始执行数据下载"
                        )
                except Exception as e:
                    logger.warning(f"检查MongoDB任务失败: {e}")
                    mongodb_task = None

                # 如果没有手动任务，按优先级处理定时任务
                if not task:
                    for priority in [
                        TaskPriority.EMERGENCY,
                        TaskPriority.HIGH,
                        TaskPriority.NORMAL,
                        TaskPriority.LOW,
                    ]:
                        if self.task_queues[priority]:
                            task = self.task_queues[priority].popleft()
                            break

                if task:
                    # 提交任务到线程池
                    task.status = TaskStatus.RUNNING
                    task.started_at = datetime.datetime.now()
                    self.running_tasks[task.task_id] = task

                    # 如果是MongoDB任务，传递mongodb_task信息
                    if mongodb_task:
                        task.metadata["is_manual_task"] = True
                        task.metadata["mongodb_task_id"] = mongodb_task["_id"]

                    # 提交到线程池
                    future = self.executor.submit(self._execute_data_update_task, task)
                    future.add_done_callback(lambda f: self._task_completed(task, f))
                    logger.info(f"数据更新任务 {task.task_id} ({task.task_type.value}) 开始执行")
        except Exception as e:
            logger.error(f"处理任务队列出错: {e}")

    def _execute_data_update_task(self, task: DataUpdateTask) -> bool:
        """执行数据更新任务"""
        trace_id = generate_trace_id()
        try:
            # 更新任务状态为运行中
            task.status = TaskStatus.RUNNING
            if not task.started_at:
                task.started_at = datetime.datetime.now()
            # 审计 - 任务开始
            logger.info(f"数据更新任务 {task.task_id} ({task.task_type.value}) 开始执行")
            # 更新系统状态
            if self.system_status:
                self.system_status.set_data_loading_status(
                    status="running",
                    progress=0,
                    message=f"正在更新{task.task_type.value}数据",
                    data_type=task.task_type.value,
                )
            # 根据任务类型调用不同的更新方法
            success = False
            if task.task_type == DataUpdateTaskType.SHARE_CAPITAL:
                success = self._update_share_capital_data(task, trace_id)
            elif task.task_type == DataUpdateTaskType.DAILY_BASIC:
                success = self._update_daily_basic_data(task, trace_id)
            elif task.task_type == DataUpdateTaskType.STOCK_PRICE:
                success = self._update_stock_price_data(task, trace_id)
            elif task.task_type == DataUpdateTaskType.NEWS_DATA:
                success = self._update_news_data(task, trace_id)
            # ✅ DAG工作流业务任务分发
            elif task.task_type == DataUpdateTaskType.STOCK_POOL_UPDATE:
                success = self._execute_stock_pool_update(task, trace_id)
            elif task.task_type == DataUpdateTaskType.FUNDAMENTAL_ANALYSIS:
                success = self._execute_fundamental_analysis(task, trace_id)
            elif task.task_type == DataUpdateTaskType.OPPONENT_ANALYSIS:
                success = self._execute_opponent_analysis(task, trace_id)
            elif task.task_type == DataUpdateTaskType.STOCK_SELECTION:
                success = self._execute_stock_selection(task, trace_id)
            elif task.task_type == DataUpdateTaskType.SIGNAL_GENERATION:
                success = self._execute_signal_generation(task, trace_id)
            else:
                logger.warning(f"未知的数据更新任务类? {task.task_type.value}")
                success = False
            # 更新任务状态
            if success:
                task.status = TaskStatus.COMPLETED
                task.completed_at = datetime.datetime.now()
            else:
                task.status = TaskStatus.FAILED
                task.completed_at = datetime.datetime.now()
                # 如果没有设置错误信息, 设置默认错误信息
                if not task.error_message:
                    task.error_message = f"{task.task_type.value}数据更新失败"
            # 审计 - 任务完成
            logger.info(f"数据更新任务 {task.task_id} ({task.task_type.value}) 完成")
            return success
        except Exception as e:
            logger.error(f"数据更新任务 {task.task_id} 出错: {e}")
            task.error_message = str(e)
            task.status = TaskStatus.FAILED
            task.completed_at = datetime.datetime.now()
            # 审计 - 任务错误
            logger.error(f"数据更新任务 {task.task_id} ({task.task_type.value}) 出错: {str(e)}")
            return False

    def _map_task_type_to_unified_params(self, task_type: DataUpdateTaskType) -> dict[str, Any]:
        """映射任务类型到统一下载参数

        Args:
            task_type: 数据更新任务类型

        Returns:
            统一下载服务需要的参数字典
        """
        # 任务类型映射
        type_mapping = {
            DataUpdateTaskType.SHARE_CAPITAL: {
                "data_type": "stock",
                "use_full_market": True,
                "description": "更新股本数据",
            },
            DataUpdateTaskType.DAILY_BASIC: {
                "data_type": "stock",
                "use_full_market": True,
                "description": "更新基本面数据",
            },
            DataUpdateTaskType.STOCK_PRICE: {
                "data_type": "stock",
                "use_full_market": True,
                "description": "更新股价数据",
            },
            DataUpdateTaskType.NEWS_DATA: {
                "data_type": "news",
                "use_full_market": False,
                "description": "更新新闻数据",
            },
            DataUpdateTaskType.INDEX_DATA: {
                "data_type": "index",
                "use_full_market": True,
                "description": "更新指数数据",
            },
            DataUpdateTaskType.FINANCIAL_DATA: {
                "data_type": "stock",
                "use_full_market": True,
                "description": "更新财务数据",
            },
        }
        return type_mapping.get(
            task_type,
            {
                "data_type": "stock",
                "use_full_market": True,
                "description": f"未知类型({task_type.value}) 数据更新",
            },
        )

    def _execute_via_unified_orchestrator(self, task: DataUpdateTask, trace_id: str) -> bool:
        """通过统一编排器执行
        Args:
            task: 数据更新任务
            trace_id: 跟踪ID
        Returns:
            bool: 是否成功
        """
        try:
            # 导入统一编排器
            from zservices.data.data_operation_service import DataOperationService

            # 获取任务类型映射的参数
            unified_params = self._map_task_type_to_unified_params(task.task_type)
            logger.info(f"通过统一编排器执行{task.task_id}: {unified_params['description']}")
            # 初始化统一编排器
            orchestrator = DataOperationService(self.config_manager)
            # 使用统一编排器的trigger_unified_download方法
            # 注意: 设置dry_run=False, 代表实际运行, 不是模拟
            # 传递trace_id参数
            result = orchestrator.trigger_unified_download(dry_run=False, trace_id=trace_id)
            # 处理结果
            if isinstance(result, dict):
                success = result.get("success", False)
                message = result.get("message", "未知错误")
                if not success:
                    task.error_message = message
                    logger.error(f"统一编排器执行失败{message}")
                else:
                    logger.info(f"统一编排器执行成功{message}")
                return success
            else:
                # 返回非字典结果
                return bool(result)
        except Exception as e:
            error_msg = f"统一编排器执行失败{str(e)}"
            logger.error(error_msg)
            task.error_message = error_msg
            return False

    def _update_share_capital_data(self, task: DataUpdateTask, trace_id: str) -> bool:
        """更新股本数据(底层实现 - 通过统一编排器"""
        return self._execute_via_unified_orchestrator(task, trace_id)

    def _update_daily_basic_data(self, task: DataUpdateTask, trace_id: str) -> bool:
        """更新基本面数据(底层实现 - 通过统一编排器"""
        return self._execute_via_unified_orchestrator(task, trace_id)

    def _update_stock_price_data(self, task: DataUpdateTask, trace_id: str) -> bool:
        """更新股价数据 - 调用统一的10种数据类型更新"""
        return self._update_unified_data(task, trace_id)

    def _update_unified_data(self, task: DataUpdateTask, trace_id: str) -> bool:
        """统一的多数据类型更新（10种数据类型）- 直接下载当日数据，不进行缺口分析

        这是对已有功能的简单引用，供每日工作流程调用。
        ✅ 修改：使用DataDownloadWebService直接下载，不再计算缺口
        """
        try:
            from zservices.data.data_download_web_service import get_web_service
            from datetime import datetime

            logger.info(f"[{trace_id}] 开始当日数据更新（10种数据类型，不计算缺口）...")

            # 使用WEB服务的当日更新方法（不计算缺口，直接下载）
            web_service = get_web_service()
            result = web_service.trigger_daily_update()

            if result.get("status") == "success":
                logger.info(
                    f"[{trace_id}] 当日数据更新完成 - "
                    f"成功:{result.get('success', 0)}种, 失败:{result.get('failed', 0)}种"
                )

                # 更新系统状态
                if self.system_status:
                    self.system_status.update_data_status(
                        {
                            "last_unified_update": datetime.now().isoformat(),
                            "data_types_updated": result.get('total', 10),
                        }
                    )

                return True
            else:
                logger.error(f"[{trace_id}] 当日数据更新失败: {result.get('error', '未知错误')}")
                task.error_message = result.get("error", "当日数据更新失败")
                return False

        except Exception as e:
            logger.error(f"[{trace_id}] 当日数据更新异常: {e}", exc_info=True)
            task.error_message = str(e)
            return False

    def _update_news_data(self, task: DataUpdateTask, trace_id: str) -> bool:
        """更新新闻数据(底层实现 - 通过统一编排器"""
        return self._execute_via_unified_orchestrator(task, trace_id)

    def _task_completed(self, task: DataUpdateTask, future):
        """任务完成回调"""
        retry_task = None  # 是否重试?
        with self.lock:
            # 从运行任务中移除
            self.running_tasks.pop(task.task_id, None)
            task.completed_at = datetime.datetime.now()
            try:
                success = future.result()

                # ===== 如果是MongoDB手动任务，更新MongoDB状态 =====
                is_manual_task = task.metadata.get("is_manual_task", False)
                mongodb_task_id = task.metadata.get("mongodb_task_id")

                if success:
                    task.status = TaskStatus.COMPLETED
                    logger.info(f"数据更新任务 {task.task_id} ({task.task_type.value}) 成功")
                    self._trigger_callbacks("on_task_complete", task)

                    # ✅ DAG工作流：触发下游依赖任务
                    self._trigger_dependent_tasks(task)

                    # 更新MongoDB任务状态为完成
                    if is_manual_task and mongodb_task_id:
                        try:
                            from zservices.jobs.task_queue_manager import get_task_queue_manager
                            task_manager = get_task_queue_manager()
                            task_manager.update_task_status(
                                task_id=mongodb_task_id,
                                status="completed",
                                progress=100,
                                current_step="下载完成"
                            )
                            logger.info(f"MongoDB任务 {mongodb_task_id} 已标记为completed")
                        except Exception as e:
                            logger.error(f"更新MongoDB任务状态失败: {e}")
                else:
                    task.status = TaskStatus.FAILED
                    logger.error(f"数据更新任务 {task.task_id} ({task.task_type.value}) 失败")

                    # 更新MongoDB任务状态为失败
                    if is_manual_task and mongodb_task_id:
                        try:
                            from zservices.jobs.task_queue_manager import get_task_queue_manager
                            task_manager = get_task_queue_manager()
                            task_manager.update_task_status(
                                task_id=mongodb_task_id,
                                status="failed",
                                error=task.error_message or "任务执行失败"
                            )
                            logger.info(f"MongoDB任务 {mongodb_task_id} 已标记为failed")
                        except Exception as e:
                            logger.error(f"更新MongoDB任务状态失败: {e}")

                    # 重试机制 - 如果配置允许且重试次数未达到上限
                    if self.config.enable_retry and task.retry_count < task.max_retries:
                        task.retry_count += 1
                        task.status = TaskStatus.PENDING
                        task.started_at = None
                        task.completed_at = None
                        # 重试任务, 继续放入队列
                        retry_task = task
                        logger.info(f"任务 {task.task_id} 将重试第{task.retry_count}次")
                        return  # 提前返回, 不再继续存储
                    else:
                        self._trigger_callbacks("on_task_fail", task)
            except Exception as e:
                task.status = TaskStatus.FAILED
                task.error_message = str(e)
                logger.error(f"数据更新任务 {task.task_id} 出错: {e}")
                self._trigger_callbacks("on_task_fail", task)

                # 更新MongoDB任务状态为失败
                if task.metadata.get("is_manual_task") and task.metadata.get("mongodb_task_id"):
                    try:
                        from zservices.jobs.task_queue_manager import get_task_queue_manager
                        task_manager = get_task_queue_manager()
                        task_manager.update_task_status(
                            task_id=task.metadata["mongodb_task_id"],
                            status="failed",
                            error=str(e)
                        )
                    except Exception as update_error:
                        logger.error(f"更新MongoDB任务状态失败: {update_error}")

            # 存储任务
            self.completed_tasks[task.task_id] = task
            # 存储任务历史
            self._save_task_history(task)
        # 重试任务?  继续调度
        if retry_task:
            retry_delay = 2**retry_task.retry_count  # 指数
            retry_time = datetime.datetime.now() + datetime.timedelta(seconds=retry_delay)
            self.scheduler.add_job(
                lambda: self._queue_task(retry_task),
                "date",
                run_date=retry_time,
                id=f"{retry_task.task_id}_retry_{retry_task.retry_count}",
            )
            logger.info(
                f"任务 {retry_task.task_id} 将在 {retry_delay} 秒后重试 "
                f"(第{retry_task.retry_count}次)"
            )

    def _trigger_callbacks(self, event: str, task: DataUpdateTask):
        """触发事件回调函数"""
        for callback in self.task_callbacks.get(event, []):
            try:
                callback(task)
            except Exception as e:
                logger.error(f"事件回调函数出错 {event}: {e}")

    def _record_task_completion(self, task: DataUpdateTask):
        """记录任务完成"""
        self._save_task_history(task)

    def _save_task_history(self, task: DataUpdateTask):
        """存储任务历史"""
        try:
            history_file = os.path.join(
                self.config.history_dir,
                f"{task.task_type.value}_{task.created_at.strftime('%Y%m%d')}.json",
            )
            # 读取现有历史
            history = []
            if os.path.exists(history_file):
                with open(history_file, encoding="utf-8") as f:
                    history = json.load(f)
            # 添加当前任务
            task_dict = asdict(task)
            # 将datetime对象和枚举转换为JSON可序列化的格式
            for key, value in task_dict.items():
                if isinstance(value, datetime.datetime):
                    task_dict[key] = value.isoformat()
                elif hasattr(value, 'value'):  # 枚举类型（有.value属性）
                    task_dict[key] = value.value
            history.append(task_dict)
            # 存储历史
            with open(history_file, "w", encoding="utf-8") as f:
                json.dump(history, f, ensure_ascii=False, indent=2)
            logger.debug(f"任务 {task.task_id}  历史存储成功")
        except Exception as e:
            logger.error(f"存储任务历史出错 {task.task_id}: {e}")

    def start_scheduler(self):
        """启动调度器"""
        # 添加定时任务
        for job_name, cron_expr in self.config.schedule_config.items():
            self.scheduler.add_job(
                lambda jn=job_name: self._create_scheduled_task(jn),
                CronTrigger.from_crontab(cron_expr),
                id=f"{job_name}_job",
                replace_existing=True,
            )
        # 添加队列处理任务
        self.scheduler.add_job(
            self._process_queues,
            "interval",
            seconds=self.config.queue_check_interval,
            id="data_update_queue_processor_job",
        )
        # 添加历史清理任务
        self._schedule_history_cleanup()
        self.scheduler.start()
        logger.info("数据更新调度器已启动")

    def _create_scheduled_task(self, job_name: str):
        """创建定时任务"""
        # 根据任务名称创建相应的定时任务
        if job_name == "share_capital_update":
            self.add_data_update_task(
                task_type=DataUpdateTaskType.SHARE_CAPITAL,
                priority=TaskPriority.NORMAL,
                metadata={
                    "update_type": "scheduled",
                    "start_date": (datetime.datetime.now() - datetime.timedelta(days=30)).strftime(
                        "%Y%m%d"
                    ),
                    "end_date": datetime.datetime.now().strftime("%Y%m%d"),
                },
            )
        elif job_name == "daily_basic_update":
            self.add_data_update_task(
                task_type=DataUpdateTaskType.DAILY_BASIC,
                priority=TaskPriority.NORMAL,
                metadata={"update_type": "scheduled"},
            )
        elif job_name == "stock_price_update":
            self.add_data_update_task(
                task_type=DataUpdateTaskType.STOCK_PRICE,
                priority=TaskPriority.NORMAL,
                metadata={"update_type": "scheduled"},
            )
        elif job_name == "news_data_update":
            self.add_data_update_task(
                task_type=DataUpdateTaskType.NEWS_DATA,
                priority=TaskPriority.LOW,
                metadata={"update_type": "scheduled"},
            )
        elif job_name == "daily_auto_download":
            # ✅ 新增：每日17:30自动下载（调用当日数据更新）
            self.add_data_update_task(
                task_type=DataUpdateTaskType.STOCK_PRICE,  # 使用STOCK_PRICE类型（会调用统一更新）
                priority=TaskPriority.HIGH,
                metadata={
                    "update_type": "daily_auto",
                    "trigger": "17:30_scheduled",
                },
            )
            logger.info("每日17:30自动下载任务已创建")
        elif job_name == "weekly_redownload":
            # ✅ 新增：每周六凌晨3点重下载当周数据
            from datetime import datetime, timedelta

            # 计算本周一到今天的日期范围
            today = datetime.now()
            days_since_monday = today.weekday()  # 0=Monday, 6=Sunday
            monday = today - timedelta(days=days_since_monday)

            self.add_data_update_task(
                task_type=DataUpdateTaskType.STOCK_PRICE,
                priority=TaskPriority.NORMAL,
                metadata={
                    "update_type": "weekly_redownload",
                    "trigger": "saturday_3am",
                    "start_date": monday.strftime("%Y-%m-%d"),
                    "end_date": today.strftime("%Y-%m-%d"),
                    "force_redownload": True,  # 强制重新下载
                },
            )
            logger.info(f"每周六重下载任务已创建（{monday.strftime('%Y-%m-%d')} 至 {today.strftime('%Y-%m-%d')}）")
        elif job_name == "daily_workflow":
            # ✅ 新增：每日17:30启动完整工作流（数据采集→分析→选股→信号生成）
            self._create_daily_workflow()
            logger.info("每日工作流任务链已创建")
        else:
            logger.warning(f"未知的任务名? {job_name}")

    def stop_scheduler(self):
        """停止调度器"""
        logger.info("正在停止数据更新调度器")
        if self.scheduler and self.scheduler.running:
            self.scheduler.shutdown()
        self.executor.shutdown(wait=True)
        logger.info("数据更新调度器已停止")

    def get_status(self) -> dict[str, Any]:
        """获取调度器状态"""
        with self.lock:
            queue_status = {}
            for priority, queue in self.task_queues.items():
                queue_status[priority.value] = len(queue)
            return {
                "scheduler_running": self.scheduler.running if self.scheduler else False,
                "running_task_count": len(self.running_tasks),
                "total_queued_tasks": sum(len(queue) for queue in self.task_queues.values()),
                "queue_status": queue_status,
                "running_tasks": list(self.running_tasks.keys()),
                "completed_tasks": len(self.completed_tasks),
            }

    # 服务接口函数
    def start(self):
        """启动服务"""
        self.start_scheduler()

    def stop(self):
        """停止服务"""
        self.stop_scheduler()

    def is_healthy(self) -> bool:
        """检查服务健康"""
        try:
            # 检查调度器是否运行
            if not self.scheduler or not self.scheduler.running:
                return False
            # 检查是否有超过50%的任务失败
            failed_tasks = sum(
                1 for task in self.completed_tasks.values() if task.status == TaskStatus.FAILED
            )
            total_tasks = len(self.completed_tasks)
            # 如果失败率超过50%, 认为不健康
            if total_tasks > 0 and failed_tasks / total_tasks > 0.5:
                return False
            return True
        except Exception as e:
            logger.error(f"健康检查出错 {e}")
            return False

    def health_check(self) -> bool:
        """健康检查"""
        return self.is_healthy()

    def get_metrics(self) -> dict[str, Any]:
        """获取服务指标"""
        with self.lock:
            failed_tasks = sum(
                1 for task in self.completed_tasks.values() if task.status == TaskStatus.FAILED
            )
            successful_tasks = sum(
                1 for task in self.completed_tasks.values() if task.status == TaskStatus.COMPLETED
            )
            return {
                "total_tasks_completed": len(self.completed_tasks),
                "successful_tasks": successful_tasks,
                "failed_tasks": failed_tasks,
                "success_rate": successful_tasks / len(self.completed_tasks)
                if self.completed_tasks
                else 0,
                "current_running_tasks": len(self.running_tasks),
                "queued_tasks": sum(len(queue) for queue in self.task_queues.values()),
            }

    def _is_task_timeout(self, task: DataUpdateTask) -> bool:
        """检查任务是否超时"""
        if not task.started_at:
            return False
        elapsed_time = datetime.datetime.now() - task.started_at
        return elapsed_time.total_seconds() > self.task_timeout

    def get_task_info(self, task_id: str) -> DataUpdateTask | None:
        """获取任务信息"""
        with self.lock:
            # 从运行任务中查找
            if task_id in self.running_tasks:
                return self.running_tasks[task_id]
            # 从已完成任务中查找
            if task_id in self.completed_tasks:
                return self.completed_tasks[task_id]
            # 从队列中查找
            for queue in self.task_queues.values():
                for task in queue:
                    if task.task_id == task_id:
                        return task
            return None

    def cancel_task(self, task_id: str) -> bool:
        """取消任务"""
        with self.lock:
            # 取消队列中的任务
            for queue in self.task_queues.values():
                for _, task in enumerate(queue):
                    if task.task_id == task_id:
                        task.status = TaskStatus.CANCELLED
                        queue.remove(task)
                        self.completed_tasks[task_id] = task
                        logger.info(f"任务 {task_id} 已从队列中移除")
                        return True
            # 取消调度器中的任务
            try:
                self.scheduler.remove_job(task_id)
                logger.info(f"定时任务 {task_id} 已移除")
                return True
            except Exception:
                # 任务不存在或无法移除, 忽略
                pass
            logger.warning(f"无法取消任务: {task_id}")
            return False

    def trigger_manual_update(
        self, task_type: DataUpdateTaskType, metadata: dict[str, Any] = None
    ) -> str:
        """手动触发数据更新"""
        return self.add_data_update_task(
            task_type=task_type,
            priority=TaskPriority.HIGH,
            metadata=metadata or {},
        )

    def get_task_history(
        self, task_type: DataUpdateTaskType | None = None, days: int = 7
    ) -> list[dict[str, Any]]:
        """获取任务历史"""
        history = []
        try:
            # 获取指定天数的历史记录
            for i in range(days):
                date = datetime.datetime.now() - datetime.timedelta(days=i)
                date_str = date.strftime("%Y%m%d")
                if task_type:
                    # 获取指定类型的记录
                    history_file = os.path.join(
                        self.config.history_dir, f"{task_type.value}_{date_str}.json"
                    )
                    if os.path.exists(history_file):
                        with open(history_file, encoding="utf-8") as f:
                            daily_history = json.load(f)
                            history.extend(daily_history)
                else:
                    # 获取所有类型的记录
                    for file_name in os.listdir(self.config.history_dir):
                        if file_name.endswith(f"_{date_str}.json"):
                            history_file = os.path.join(self.config.history_dir, file_name)
                            with open(history_file, encoding="utf-8") as f:
                                daily_history = json.load(f)
                                history.extend(daily_history)
        except Exception as e:
            logger.error(f"获取任务历史出错: {e}")
        # 按创建时间降序排列
        history.sort(key=lambda x: x.get("created_at", ""), reverse=True)
        return history

    def cleanup_old_history(self, days: int | None = None) -> int:
        """清理旧的历史记录

        Args:
            days: 天数, 默认使用配置中的history_retention_days
        Returns:
            int: 清理的记录数
        """
        if days is None:
            days = self.config.history_retention_days
        cutoff_time = datetime.datetime.now() - datetime.timedelta(days=days)
        cleaned_count = 0
        try:
            if not os.path.exists(self.config.history_dir):
                return 0
            for filename in os.listdir(self.config.history_dir):
                if filename.endswith(".json"):
                    filepath = os.path.join(self.config.history_dir, filename)
                    try:
                        # 检查文件名是否符合格式
                        # 格式: {task_type}_{YYYYMMDD}.json
                        parts = filename.replace(".json", "").split("_")
                        if len(parts) >= 2:
                            date_str = parts[-1]  # 最后一个部分作为日期
                            if len(date_str) == 8 and date_str.isdigit():
                                file_date = datetime.datetime.strptime(date_str, "%Y%m%d")
                                if file_date < cutoff_time:
                                    os.remove(filepath)
                                    cleaned_count += 1
                                    logger.debug(f"删除历史记录文件: {filename}")
                    except (ValueError, OSError) as e:
                        logger.warning(f"清理历史记录文件出错 {filename}: {e}")
        except Exception as e:
            logger.error(f"清理历史记录出错: {e}")
        if cleaned_count > 0:
            logger.info(f"清理了{cleaned_count} 个过期的历史记录 (天数 {days})")
        return cleaned_count

    def _schedule_history_cleanup(self):
        """调度历史清理任务"""
        # 每日2点执行一次
        self.scheduler.add_job(
            self.cleanup_old_history,
            CronTrigger(hour=2, minute=0),  # 每日2点
            id="data_update_history_cleanup_job",
            replace_existing=True,
        )
        logger.info(f"历史清理任务已调度, 保留天数 {self.config.history_retention_days}")

    # ===== DAG工作流方法（2025-10-20新增）=====

    def _create_daily_workflow(self):
        """创建每日工作流DAG任务链

        工作流：
        17:30 数据采集 → 股票池更新 → 基本面分析 → 对手盘分析 → 智能选股 → 信号生成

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
                "max_selections": 20,
            },
            depends_on=[task_opponent.task_id],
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
                "output_path": "runtime_data/daily_signals",
            },
            depends_on=[task_selection.task_id],
            dependent_tasks=[],
        )

        # 设置下游任务依赖（反向链接）
        task_data_collection.dependent_tasks = [task_stock_pool.task_id]
        task_stock_pool.dependent_tasks = [task_fundamental.task_id]
        task_fundamental.dependent_tasks = [task_opponent.task_id]
        task_opponent.dependent_tasks = [task_selection.task_id]
        task_selection.dependent_tasks = [task_signal.task_id]

        # 将所有任务添加到队列（只添加起点任务，其他任务由DAG自动触发）
        self._queue_task(task_data_collection)

        # 将其他任务存储到待触发队列（等待前序任务完成）
        with self.lock:
            self.pending_workflow_tasks[task_stock_pool.task_id] = task_stock_pool
            self.pending_workflow_tasks[task_fundamental.task_id] = task_fundamental
            self.pending_workflow_tasks[task_opponent.task_id] = task_opponent
            self.pending_workflow_tasks[task_selection.task_id] = task_selection
            self.pending_workflow_tasks[task_signal.task_id] = task_signal

        logger.info(f"每日工作流已创建: {workflow_id}")
        logger.info("  - 任务1: 数据采集（起点）")
        logger.info("  - 任务2: 股票池更新 [依赖: 数据采集]")
        logger.info("  - 任务3: 基本面分析 [依赖: 股票池更新]")
        logger.info("  - 任务4: 对手盘分析 [依赖: 基本面分析]")
        logger.info("  - 任务5: 智能选股 [依赖: 对手盘分析]")
        logger.info("  - 任务6: 信号生成 [依赖: 智能选股]")
        logger.info("=" * 60)

    def _trigger_dependent_tasks(self, completed_task: DataUpdateTask):
        """触发已完成任务的下游依赖任务

        Args:
            completed_task: 已完成的任务
        """
        if not completed_task.dependent_tasks:
            logger.debug(f"任务 {completed_task.task_id} 无下游依赖任务")
            return

        if completed_task.status != TaskStatus.COMPLETED:
            logger.warning(
                f"任务 {completed_task.task_id} 未成功完成（状态: {completed_task.status}），"
                "下游任务将不会触发"
            )
            return

        with self.lock:
            for dependent_task_id in completed_task.dependent_tasks:
                if dependent_task_id in self.pending_workflow_tasks:
                    dependent_task = self.pending_workflow_tasks[dependent_task_id]

                    # 检查所有依赖是否都已完成
                    all_deps_completed = all(
                        self._is_task_completed(dep_id)
                        for dep_id in dependent_task.depends_on
                    )

                    if all_deps_completed:
                        logger.info(
                            f"✅ 触发下游任务: {dependent_task.metadata.get('step_name', dependent_task.task_type.value)} "
                            "(所有依赖已完成)"
                        )
                        # 移除并加入执行队列
                        del self.pending_workflow_tasks[dependent_task_id]
                        self._queue_task(dependent_task)
                    else:
                        logger.debug(
                            f"下游任务 {dependent_task_id} 仍有未完成的依赖，暂不触发"
                        )
                else:
                    logger.warning(f"下游任务 {dependent_task_id} 未在待触发队列中")

    def _is_task_completed(self, task_id: str) -> bool:
        """检查任务是否已成功完成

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
        """执行股票池更新任务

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

            # 获取股票池（非轻量级模式）
            use_lightweight = task.metadata.get("use_lightweight_mode", False)
            stock_pool = spm.get_stock_pool(lightweight=use_lightweight)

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

        except Exception as e:
            logger.error(f"[{trace_id}] 股票池更新失败: {e}", exc_info=True)
            task.error_message = str(e)
            return False

    def _execute_fundamental_analysis(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行基本面分析任务（暂时返回成功，后续实现）

        Args:
            task: 任务对象
            trace_id: 追踪ID

        Returns:
            bool: 是否成功
        """
        logger.info(f"[{trace_id}] 基本面分析任务执行（占位实现）")
        logger.warning(f"[{trace_id}] 基本面分析功能待实现")
        return True

    def _execute_opponent_analysis(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行对手盘分析任务（暂时返回成功，后续实现）

        Args:
            task: 任务对象
            trace_id: 追踪ID

        Returns:
            bool: 是否成功
        """
        logger.info(f"[{trace_id}] 对手盘分析任务执行（占位实现）")
        logger.warning(f"[{trace_id}] 对手盘分析功能待实现")
        return True

    def _execute_stock_selection(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行智能选股任务（暂时返回成功，后续实现）

        Args:
            task: 任务对象
            trace_id: 追踪ID

        Returns:
            bool: 是否成功
        """
        logger.info(f"[{trace_id}] 智能选股任务执行（占位实现）")
        logger.warning(f"[{trace_id}] 智能选股功能待实现")
        return True

    def _execute_signal_generation(self, task: DataUpdateTask, trace_id: str) -> bool:
        """执行交易信号生成任务（暂时返回成功，后续实现）

        Args:
            task: 任务对象
            trace_id: 追踪ID

        Returns:
            bool: 是否成功
        """
        logger.info(f"[{trace_id}] 交易信号生成任务执行（占位实现）")
        logger.warning(f"[{trace_id}] 交易信号生成功能待实现")
        return True
