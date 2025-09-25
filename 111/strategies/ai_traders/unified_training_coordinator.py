"""统一训练协调器

整合strategies/training_manager.py和news/training_coordinator.py的功能，
提供统一的训练任务调度、队列管理和执行协调。
"""

import datetime
import json
import logging
import os
import threading
import uuid

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from .model_persistence_manager import ModelPersistenceManager
from .unified_training_engine import TrainingConfig, TrainingMode, TrainingResult

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


class TaskPriority(Enum):
    """任务优先级"""
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    EMERGENCY = "emergency"


class TaskStatus(Enum):
    """任务状态"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class TrainingTask:
    """训练任务定义"""
    task_id: str
    task_type: str
    training_config: TrainingConfig
    priority: TaskPriority = TaskPriority.NORMAL
    created_at: datetime.datetime = None
    scheduled_at: Optional[datetime.datetime] = None
    started_at: Optional[datetime.datetime] = None
    completed_at: Optional[datetime.datetime] = None
    status: TaskStatus = TaskStatus.PENDING
    result: Optional[TrainingResult] = None
    error: Optional[str] = None
    metadata: Dict[str, Any] = None
    
    def __post_init__(self):
        if self.created_at is None:
            self.created_at = datetime.datetime.now()
        if self.metadata is None:
            self.metadata = {}


@dataclass
class CoordinatorConfig:
    """协调器配置"""
    max_concurrent_tasks: int = 2
    history_dir: str = "data_cache/training_history"
    schedule_config: Dict[str, str] = None
    enable_distributed: bool = False
    queue_check_interval: int = 10
    task_timeout: int = 3600  # 1小时超时
    
    def __post_init__(self):
        if self.schedule_config is None:
            self.schedule_config = {
                "full_training": "0 1 * * 5",  # 每周五凌晨1点
                "incremental_training": "0 3 * * *",  # 每天凌晨3点
                "market_analysis": "0 */6 * * *",  # 每6小时
            }


class UnifiedTrainingCoordinator:
    """统一训练协调器
    
    整合训练任务调度、队列管理、执行协调等功能，
    支持优先级队列、定时调度、紧急任务处理等。
    """
    
    def __init__(self, config: CoordinatorConfig = None):
        self.config = config or CoordinatorConfig()
        
        # 确保历史目录存在
        os.makedirs(self.config.history_dir, exist_ok=True)
        
        # 任务队列和状态管理
        self.task_queues = {
            TaskPriority.EMERGENCY: deque(),
            TaskPriority.HIGH: deque(),
            TaskPriority.NORMAL: deque(),
            TaskPriority.LOW: deque()
        }
        self.running_tasks: Dict[str, TrainingTask] = {}
        self.completed_tasks: Dict[str, TrainingTask] = {}
        
        # 执行器和调度器
        self.executor = ThreadPoolExecutor(max_workers=self.config.max_concurrent_tasks)
        self.scheduler = BackgroundScheduler()
        self.lock = threading.Lock()
        
        # 训练引擎和持久化管理器
        self.training_engine = None  # 将在需要时由具体实现注入
        self.model_manager = ModelPersistenceManager()
        
        # 回调函数注册
        self.task_callbacks: Dict[str, List[Callable]] = {
            "on_task_start": [],
            "on_task_complete": [],
            "on_task_fail": [],
            "on_emergency_event": []
        }
        
        logger.info(f"统一训练协调器初始化完成，最大并发任务数: {self.config.max_concurrent_tasks}")
    
    def register_callback(self, event_type: str, callback: Callable):
        """注册事件回调函数"""
        if event_type in self.task_callbacks:
            self.task_callbacks[event_type].append(callback)
            logger.info(f"已注册 {event_type} 回调函数")
        else:
            raise ValueError(f"不支持的事件类型: {event_type}")
    
    def _trigger_callbacks(self, event_type: str, task: TrainingTask, **kwargs):
        """触发事件回调"""
        for callback in self.task_callbacks.get(event_type, []):
            try:
                callback(task, **kwargs)
            except Exception as e:
                logger.error(f"回调函数执行失败 {event_type}: {e}")
    
    def add_training_task(
        self,
        task_type: str,
        training_config: TrainingConfig,
        priority: TaskPriority = TaskPriority.NORMAL,
        scheduled_at: Optional[datetime.datetime] = None,
        metadata: Dict[str, Any] = None
    ) -> str:
        """添加训练任务"""
        task_id = str(uuid.uuid4())
        task = TrainingTask(
            task_id=task_id,
            task_type=task_type,
            training_config=training_config,
            priority=priority,
            scheduled_at=scheduled_at,
            metadata=metadata or {}
        )
        
        with self.lock:
            if scheduled_at and scheduled_at > datetime.datetime.now():
                # 定时任务，添加到调度器
                self.scheduler.add_job(
                    lambda: self._queue_task(task),
                    "date",
                    run_date=scheduled_at,
                    id=task_id
                )
                logger.info(f"定时任务 {task_id} ({task_type}) 已调度到 {scheduled_at}")
            else:
                # 立即执行任务，添加到队列
                self._queue_task(task)
        
        return task_id
    
    def _queue_task(self, task: TrainingTask):
        """将任务添加到相应优先级队列"""
        with self.lock:
            self.task_queues[task.priority].append(task)
            logger.info(f"任务 {task.task_id} ({task.task_type}) 已添加到 {task.priority.value} 优先级队列")
        
        # 尝试处理队列
        self._process_queues()
    
    def trigger_emergency_training(
        self,
        task_type: str,
        training_config: TrainingConfig,
        event_data: Dict[str, Any] = None
    ) -> str:
        """触发紧急训练任务"""
        logger.warning(f"紧急事件触发: {event_data}")
        
        # 触发紧急事件回调
        emergency_task = TrainingTask(
            task_id="emergency_" + str(uuid.uuid4()),
            task_type=task_type,
            training_config=training_config,
            priority=TaskPriority.EMERGENCY,
            metadata={"event_data": event_data or {}}
        )
        
        self._trigger_callbacks("on_emergency_event", emergency_task, event_data=event_data)
        
        return self.add_training_task(
            task_type=task_type,
            training_config=training_config,
            priority=TaskPriority.EMERGENCY,
            metadata={"event_data": event_data or {}}
        )
    
    def _process_queues(self):
        """处理任务队列"""
        with self.lock:
            if len(self.running_tasks) >= self.config.max_concurrent_tasks:
                return  # 所有工作线程都忙碌
            
            # 按优先级处理任务
            task = None
            for priority in [TaskPriority.EMERGENCY, TaskPriority.HIGH, TaskPriority.NORMAL, TaskPriority.LOW]:
                if self.task_queues[priority]:
                    task = self.task_queues[priority].popleft()
                    break
            
            if task is None:
                return  # 没有待处理任务
            
            # 提交任务执行
            task.status = TaskStatus.RUNNING
            task.started_at = datetime.datetime.now()
            self.running_tasks[task.task_id] = task
            
            future = self.executor.submit(self._execute_training_task, task)
            future.add_done_callback(lambda f: self._task_completed(task.task_id, f))
            
            logger.info(f"任务 {task.task_id} ({task.task_type}) 开始执行")
            self._trigger_callbacks("on_task_start", task)
    
    def _execute_training_task(self, task: TrainingTask) -> TrainingResult:
        """执行训练任务"""
        try:
            logger.info(f"开始执行训练任务 {task.task_id} ({task.task_type})")
            
            # 使用统一训练引擎执行训练
            result = self.training_engine.train(task.training_config)
            
            # 保存模型（如果训练成功）
            if result.success and result.model_path:
                model_metadata = {
                    "task_id": task.task_id,
                    "task_type": task.task_type,
                    "training_mode": task.training_config.mode.value,
                    "created_at": datetime.datetime.now().isoformat(),
                    "performance_metrics": result.metrics
                }
                
                # 使用模型持久化管理器保存
                self.model_manager.save_model(
                    model_path=result.model_path,
                    model_name=f"{task.task_type}_{task.task_id}",
                    metadata=model_metadata
                )
            
            logger.info(f"训练任务 {task.task_id} 执行完成")
            return result
            
        except Exception as e:
            logger.error(f"训练任务 {task.task_id} 执行失败: {e}")
            return TrainingResult(
                success=False,
                error=str(e),
                metrics={},
                model_path=None,
                training_history=[]
            )
    
    def _task_completed(self, task_id: str, future):
        """任务完成回调"""
        with self.lock:
            task = self.running_tasks.pop(task_id, None)
            if task is None:
                logger.warning(f"任务 {task_id} 不在运行任务列表中")
                return
        
        try:
            result = future.result()
            task.result = result
            task.completed_at = datetime.datetime.now()
            
            if result.success:
                task.status = TaskStatus.COMPLETED
                logger.info(f"任务 {task_id} 成功完成")
                self._trigger_callbacks("on_task_complete", task, result=result)
            else:
                task.status = TaskStatus.FAILED
                task.error = result.error
                logger.error(f"任务 {task_id} 执行失败: {result.error}")
                self._trigger_callbacks("on_task_fail", task, error=result.error)
                
        except Exception as e:
            task.status = TaskStatus.FAILED
            task.error = str(e)
            task.completed_at = datetime.datetime.now()
            logger.error(f"任务 {task_id} 异常失败: {e}")
            self._trigger_callbacks("on_task_fail", task, error=str(e))
        
        # 保存任务历史
        self._save_task_history(task)
        self.completed_tasks[task_id] = task
        
        # 继续处理队列
        self._process_queues()
    
    def _save_task_history(self, task: TrainingTask):
        """保存任务历史"""
        try:
            history_file = os.path.join(self.config.history_dir, f"{task.task_id}.json")
            task_dict = asdict(task)
            
            # 处理不可序列化的字段
            if task_dict.get('created_at'):
                task_dict['created_at'] = task.created_at.isoformat()
            if task_dict.get('scheduled_at'):
                task_dict['scheduled_at'] = task.scheduled_at.isoformat()
            if task_dict.get('started_at'):
                task_dict['started_at'] = task.started_at.isoformat()
            if task_dict.get('completed_at'):
                task_dict['completed_at'] = task.completed_at.isoformat()
            
            with open(history_file, 'w', encoding='utf-8') as f:
                json.dump(task_dict, f, ensure_ascii=False, indent=2)
                
            logger.debug(f"任务 {task.task_id} 历史已保存")
            
        except Exception as e:
            logger.error(f"保存任务历史失败 {task.task_id}: {e}")
    
    def start_scheduler(self):
        """启动定时调度器"""
        # 添加定时任务
        for job_name, cron_expr in self.config.schedule_config.items():
            self.scheduler.add_job(
                lambda jn=job_name: self._create_scheduled_task(jn),
                CronTrigger.from_crontab(cron_expr),
                id=f"{job_name}_job",
                replace_existing=True
            )
        
        # 添加队列处理任务
        self.scheduler.add_job(
            self._process_queues,
            "interval",
            seconds=self.config.queue_check_interval,
            id="queue_processor_job"
        )
        
        self.scheduler.start()
        logger.info("训练调度器已启动")
    
    def _create_scheduled_task(self, job_name: str):
        """创建定时任务"""
        # 根据任务名称创建相应的训练配置
        if job_name == "full_training":
            config = TrainingConfig(
                mode=TrainingMode.REINFORCEMENT_LEARNING,
                model_name=f"full_training_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}",
                epochs=100,
                batch_size=32,
                learning_rate=0.001
            )
        elif job_name == "incremental_training":
            config = TrainingConfig(
                mode=TrainingMode.SUPERVISED_LEARNING,
                model_name=f"incremental_training_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}",
                epochs=20,
                batch_size=64,
                learning_rate=0.0001
            )
        elif job_name == "market_analysis":
            config = TrainingConfig(
                mode=TrainingMode.HYBRID,
                model_name=f"market_analysis_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}",
                epochs=50,
                batch_size=16,
                learning_rate=0.0005
            )
        else:
            logger.warning(f"未知的定时任务类型: {job_name}")
            return
        
        self.add_training_task(
            task_type=job_name,
            training_config=config,
            priority=TaskPriority.NORMAL
        )
    
    def stop_scheduler(self):
        """停止调度器"""
        logger.info("正在停止训练调度器...")
        self.scheduler.shutdown()
        self.executor.shutdown(wait=True)
        logger.info("训练调度器已停止")
    
    def get_status(self) -> Dict[str, Any]:
        """获取协调器状态"""
        with self.lock:
            queue_status = {}
            for priority, queue in self.task_queues.items():
                queue_status[priority.value] = len(queue)
            
            return {
                "running_tasks": list(self.running_tasks.keys()),
                "running_task_count": len(self.running_tasks),
                "queue_status": queue_status,
                "total_queued_tasks": sum(len(q) for q in self.task_queues.values()),
                "completed_tasks": len(self.completed_tasks),
                "scheduler_running": self.scheduler.running if hasattr(self.scheduler, 'running') else False,
                "max_concurrent_tasks": self.config.max_concurrent_tasks
            }
    
    # 服务管理器接口方法
    def start(self):
        """启动服务（服务管理器接口）"""
        self.start_scheduler()
    
    def stop(self):
        """停止服务（服务管理器接口）"""
        self.stop_scheduler()
    
    def is_healthy(self) -> bool:
        """检查服务健康状态（服务管理器接口）"""
        try:
            # 检查调度器是否运行
            if not self.scheduler or not self.scheduler.running:
                return False
            
            # 检查是否有过多的失败任务
            failed_tasks = sum(1 for task in self.completed_tasks.values()
                             if task.status == TaskStatus.FAILED)
            total_tasks = len(self.completed_tasks)
            
            # 如果失败率超过30%，认为不健康（训练任务失败率要求更严格）
            if total_tasks > 0 and failed_tasks / total_tasks > 0.3:
                return False
            
            return True
        except Exception as e:
            logger.error(f"训练调度器健康检查异常: {e}")
            return False
    
    def health_check(self) -> bool:
        """健康检查（服务管理器接口）"""
        return self.is_healthy()
    
    def get_metrics(self) -> Dict[str, Any]:
        """获取服务指标（服务管理器接口）"""
        with self.lock:
            failed_tasks = sum(1 for task in self.completed_tasks.values()
                             if task.status == TaskStatus.FAILED)
            successful_tasks = sum(1 for task in self.completed_tasks.values()
                                 if task.status == TaskStatus.COMPLETED)
            
            return {
                'total_tasks_completed': len(self.completed_tasks),
                'successful_tasks': successful_tasks,
                'failed_tasks': failed_tasks,
                'success_rate': successful_tasks / len(self.completed_tasks) if self.completed_tasks else 0,
                'current_running_tasks': len(self.running_tasks),
                'queued_tasks': sum(len(queue) for queue in self.task_queues.values()),
                'max_concurrent_tasks': self.config.max_concurrent_tasks
            }
    
    def get_task_info(self, task_id: str) -> Optional[TrainingTask]:
        """获取任务信息"""
        # 检查运行中的任务
        if task_id in self.running_tasks:
            return self.running_tasks[task_id]
        
        # 检查已完成的任务
        if task_id in self.completed_tasks:
            return self.completed_tasks[task_id]
        
        # 检查队列中的任务
        with self.lock:
            for queue in self.task_queues.values():
                for task in queue:
                    if task.task_id == task_id:
                        return task
        
        return None
    
    def cancel_task(self, task_id: str) -> bool:
        """取消任务"""
        # 尝试从队列中移除
        with self.lock:
            for queue in self.task_queues.values():
                for i, task in enumerate(queue):
                    if task.task_id == task_id:
                        task.status = TaskStatus.CANCELLED
                        queue.remove(task)
                        self.completed_tasks[task_id] = task
                        logger.info(f"任务 {task_id} 已从队列中取消")
                        return True
        
        # 如果任务正在运行，无法取消
        if task_id in self.running_tasks:
            logger.warning(f"任务 {task_id} 正在运行，无法取消")
            return False
        
        logger.warning(f"未找到任务 {task_id}")
        return False
    
    def get_task_history(self, limit: int = 20, task_type: str = None) -> List[Dict[str, Any]]:
        """获取任务历史"""
        history_files = []
        for filename in os.listdir(self.config.history_dir):
            if filename.endswith('.json'):
                filepath = os.path.join(self.config.history_dir, filename)
                history_files.append(filepath)
        
        # 按修改时间排序
        history_files.sort(key=os.path.getmtime, reverse=True)
        
        history = []
        for filepath in history_files[:limit * 2]:  # 读取更多文件以便过滤
            try:
                with open(filepath, encoding='utf-8') as f:
                    task_data = json.load(f)
                    
                    # 按任务类型过滤
                    if task_type is None or task_data.get('task_type') == task_type:
                        history.append(task_data)
                        
                    if len(history) >= limit:
                        break
                        
            except Exception as e:
                logger.warning(f"读取历史文件失败 {filepath}: {e}")
        
        return history
    
    def cleanup_old_history(self, days: int = 30):
        """清理旧的任务历史"""
        cutoff_time = datetime.datetime.now() - datetime.timedelta(days=days)
        cleaned_count = 0
        
        for filename in os.listdir(self.config.history_dir):
            if filename.endswith('.json'):
                filepath = os.path.join(self.config.history_dir, filename)
                file_time = datetime.datetime.fromtimestamp(os.path.getmtime(filepath))
                
                if file_time < cutoff_time:
                    try:
                        os.remove(filepath)
                        cleaned_count += 1
                    except Exception as e:
                        logger.warning(f"删除历史文件失败 {filepath}: {e}")
        
        logger.info(f"清理了 {cleaned_count} 个旧的任务历史文件")
        return cleaned_count
