"""
训练触发协调器
协调新闻、政策、股票的不同训练周期，实现智能训练调度

核心功能：
1. 多时间窗口管理：新闻(3天)、政策(14天)、股票(7天)的协调训练
2. 优先级调度：紧急事件优先，常规任务按权重排序
3. 资源管理：避免重复训练，优化计算资源使用
4. 效果反馈：基于训练效果调整调度策略
"""

import asyncio
import heapq
import json
import threading
import time

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd

from core.logging.log_config import get_logger

from . import news_audit_trail
from .ab_testing.news_policy_ab_tester import NewsPolicyABTester
from .adaptive_news_weight_engine import AdaptiveNewsWeightEngine
from .policy_impact_evaluator import PolicyImpactEvaluator

logger = get_logger(__name__)


class TrainingType(Enum):
    """训练类型"""

    NEWS_WEIGHTS = "news_weights"  # 新闻权重训练
    POLICY_IMPACT = "policy_impact"  # 政策影响训练
    STOCK_SIGNALS = "stock_signals"  # 股票信号训练
    EMERGENCY = "emergency"  # 紧急训练


class Priority(Enum):
    """优先级"""

    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


@dataclass
class TrainingTask:
    """训练任务"""

    task_id: str
    training_type: TrainingType
    priority: Priority
    trigger_time: datetime
    expected_duration: timedelta
    parameters: Dict = field(default_factory=dict)
    dependencies: List[str] = field(default_factory=list)

    def __lt__(self, other):
        """优先级排序 - 高优先级优先，相同优先级按时间排序"""
        # 优先级值越大越优先，相同优先级时触发时间越早越优先
        return (-self.priority.value, self.trigger_time) < (-other.priority.value, other.trigger_time)


@dataclass
class TrainingResult:
    """训练结果"""

    task_id: str
    success: bool
    metrics: Dict = field(default_factory=dict)
    execution_time: timedelta = field(default_factory=lambda: timedelta(0))
    error_message: Optional[str] = None


class TrainingCoordinator:
    """
    训练触发协调器

    核心算法：
    1. 时间窗口管理：基于不同数据类型的自然更新周期
    2. 优先级队列：动态调整任务优先级
    3. 资源冲突检测：避免同时训练相同模型
    4. 效果反馈循环：基于历史结果优化调度
    """

    def __init__(
        self, config_path: str = "news/config/training_schedule.json", max_concurrent: int = 2, retry_attempts: int = 3
    ):
        """
        初始化训练协调器

        Args:
            config_path: 调度配置文件
            max_concurrent: 最大并发训练数
            retry_attempts: 重试次数
        """
        self.config_path = config_path
        self.max_concurrent = max_concurrent
        self.retry_attempts = retry_attempts

        # 初始化引擎
        self.weight_engine = AdaptiveNewsWeightEngine()
        self.policy_evaluator = PolicyImpactEvaluator()
        self.ab_tester = NewsPolicyABTester()  # 新增A/B测试框架

        # 资金行为事件集成
        try:
            from strategies.capital.fund_event_integration import FundEventIntegration

            self.fund_integration = FundEventIntegration(self)
            logger.info("资金行为事件集成初始化成功")
        except ImportError:
            self.fund_integration = None
            logger.warning("资金行为事件集成模块未找到")

        # 任务队列
        self.task_queue = []
        self.running_tasks = {}
        self.completed_tasks = {}
        self.pending_tasks = {}  # 存储依赖未满足的任务

        # 调度配置
        self.schedule_config = self._load_schedule_config()

        # 状态管理
        self.is_running = False
        self.scheduler_thread = None

        # 审计追踪
        self.audit_logger = get_logger("training_coordinator_audit")

        logger.info("TrainingCoordinator 初始化完成")

    def _load_schedule_config(self) -> Dict:
        """加载调度配置"""
        default_config = {
            "training_intervals": {
                TrainingType.NEWS_WEIGHTS.value: 3,  # 天
                TrainingType.POLICY_IMPACT.value: 14,  # 天
                TrainingType.STOCK_SIGNALS.value: 7,  # 天
                TrainingType.EMERGENCY.value: 0,  # 即时
            },
            "priority_rules": {
                "emergency_keywords": ["降准", "加息", "紧急", "突发"],
                "high_impact_threshold": 0.8,
                "market_hours_priority": "high",
            },
            "resource_limits": {"max_memory_gb": 8, "max_cpu_percent": 70, "training_timeout_hours": 2},
        }

        try:
            if Path(self.config_path).exists():
                with open(self.config_path, encoding="utf-8") as f:
                    config = json.load(f)
                # 合并配置
                for key, value in default_config.items():
                    if key not in config:
                        config[key] = value
                return config
        except Exception as e:
            logger.warning(f"调度配置加载失败，使用默认配置: {e}")

        return default_config

    def add_training_task(self, task: TrainingTask) -> str:
        """添加训练任务"""
        if not task.task_id:
            task_id = f"{task.training_type.value}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            task.task_id = task_id
        else:
            task_id = task.task_id

        # 检查依赖
        if not self._check_dependencies(task):
            logger.warning(f"任务 {task_id} 依赖未满足，延后执行")
            self.pending_tasks[task_id] = task  # 存储待处理任务
            return task_id

        # 添加到优先级队列
        heapq.heappush(self.task_queue, task)

        # 检查是否有依赖此任务的其他任务可以执行
        self._check_pending_tasks(task_id)

        # 审计记录
        self.audit_logger.info(
            {
                "action": "add_training_task",
                "task_id": task_id,
                "training_type": task.training_type.value,
                "priority": task.priority.name,
                "parameters": task.parameters,
                "expected_duration": task.expected_duration.total_seconds(),
            }
        )

        logger.info(f"训练任务已添加: {task_id}")
        return task_id

    def _check_dependencies(self, task: TrainingTask) -> bool:
        """检查任务依赖"""
        return all(dep_id in self.completed_tasks for dep_id in task.dependencies)

    def _check_pending_tasks(self, completed_task_id: str):
        """检查是否有依赖此任务的其他任务可以执行"""
        tasks_to_move = []

        for task_id, task in list(self.pending_tasks.items()):
            if self._check_dependencies(task):
                tasks_to_move.append((task_id, task))

        # 将可执行的任务移到队列中
        for task_id, task in tasks_to_move:
            del self.pending_tasks[task_id]
            heapq.heappush(self.task_queue, task)
            logger.info(f"依赖任务 {task_id} 已添加到队列")

    def schedule_regular_training(self):
        """调度定期训练任务"""
        now = datetime.now()
        self.schedule_config["training_intervals"]

        # A/B测试实验：新闻权重优化
        ab_experiment = self.ab_tester.setup_news_experiment(
            variants=["baseline_news", "enhanced_sentiment", "policy_weighted"], experiment_type="news_weight"
        )

        # 新闻权重训练（集成A/B测试）
        news_task = TrainingTask(
            task_id="",
            training_type=TrainingType.NEWS_WEIGHTS,
            priority=Priority.MEDIUM,
            trigger_time=now,
            expected_duration=timedelta(minutes=30),
            parameters={
                "ab_experiment_id": ab_experiment["experiment_id"],
                "experiment_type": ab_experiment["type"],
                "variants": ab_experiment["variants"],
                "window_size": 30,
            },
        )
        self.add_training_task(news_task)

        # 政策影响训练
        policy_task = TrainingTask(
            task_id="",
            training_type=TrainingType.POLICY_IMPACT,
            priority=Priority.MEDIUM,
            trigger_time=now,
            expected_duration=timedelta(hours=1),
            parameters={"historical_days": 90},
        )
        self.add_training_task(policy_task)

        # 股票信号训练
        stock_task = TrainingTask(
            task_id="",
            training_type=TrainingType.STOCK_SIGNALS,
            priority=Priority.MEDIUM,
            trigger_time=now,
            expected_duration=timedelta(hours=2),
            parameters={"update_all": True},
        )
        self.add_training_task(stock_task)

    async def trigger_emergency_training(self, trigger_data: Dict):
        """触发紧急训练"""
        task = TrainingTask(
            task_id="",
            training_type=TrainingType.EMERGENCY,
            priority=Priority.CRITICAL,
            trigger_time=datetime.now(),
            expected_duration=timedelta(minutes=15),
            parameters=trigger_data,
        )

        task_id = self.add_training_task(task)

        # 立即启动调度
        if not self.is_running:
            await self.start_scheduler()

        logger.warning(f"紧急训练已触发: {task_id}")
        return task_id

    async def execute_task(self, task: TrainingTask) -> TrainingResult:
        """执行训练任务"""
        start_time = datetime.now()

        try:
            logger.info(f"开始执行训练任务: {task.task_id}")

            result = None

            if task.training_type == TrainingType.NEWS_WEIGHTS:
                result = await self._execute_news_weights_training(task)
            elif task.training_type == TrainingType.POLICY_IMPACT:
                result = await self._execute_policy_impact_training(task)
            elif task.training_type == TrainingType.STOCK_SIGNALS:
                result = await self._execute_stock_signals_training(task)
            elif task.training_type == TrainingType.EMERGENCY:
                result = await self._execute_emergency_training(task)

            execution_time = datetime.now() - start_time

            training_result = TrainingResult(
                task_id=task.task_id, success=True, metrics=result or {}, execution_time=execution_time
            )

            # 审计记录
            news_audit_trail.log_training_result(
                model_name=f"{task.training_type.value}_model",
                training_type=task.training_type.value,
                metrics=result or {},
                training_duration=execution_time.total_seconds(),
                data_points=result.get("training_samples", 0) if isinstance(result, dict) else 0,
            )

            logger.info(f"训练任务完成: {task.task_id}, 耗时: {execution_time}")
            return training_result

        except Exception as e:
            execution_time = datetime.now() - start_time

            error_result = TrainingResult(
                task_id=task.task_id, success=False, execution_time=execution_time, error_message=str(e)
            )

            logger.error(f"训练任务失败: {task.task_id}, 错误: {e}")
            return error_result

    async def _execute_news_weights_training(self, task: TrainingTask) -> Dict:
        """执行新闻权重训练"""
        # 获取训练数据
        performance_data = self._collect_performance_data(task.parameters.get("window_size", 30))

        # 更新权重
        updates = self.weight_engine.update_weights_bayesian(
            performance_data, learning_rate=task.parameters.get("learning_rate", 0.1)
        )

        return {
            "updates_count": len(updates),
            "sources_updated": [u.source for u in updates],
            "total_weight_change": sum(abs(u.new_weight - u.old_weight) for u in updates),
        }

    async def _execute_policy_impact_training(self, task: TrainingTask) -> Dict:
        """执行政策影响训练"""
        # 收集历史数据
        historical_data = self._collect_policy_historical_data(task.parameters.get("historical_days", 90))

        if not historical_data.empty:
            # 训练影响系数
            self.policy_evaluator.train_coefficients(historical_data)

            return {
                "training_samples": len(historical_data),
                "industries_trained": len(historical_data["industry"].unique()),
                "avg_correlation": historical_data["policy_sentiment"].corr(historical_data["stock_return"]),
            }

        return {"message": "无足够历史数据进行训练"}

    async def _execute_stock_signals_training(self, task: TrainingTask) -> Dict:
        """执行股票信号训练"""
        # 这里应该调用股票信号训练模块
        # 暂时返回模拟结果
        return {
            "stocks_updated": 100,
            "signals_generated": 500,
            "training_duration": 120,  # 分钟
        }

    async def _execute_emergency_training(self, task: TrainingTask) -> Dict:
        """执行紧急训练"""
        trigger_data = task.parameters

        # 快速更新相关权重
        emergency_sources = trigger_data.get("sources", [])
        for source in emergency_sources:
            if source in self.weight_engine.current_weights:
                # 紧急情况下增加权重
                current = self.weight_engine.current_weights[source]
                self.weight_engine.current_weights[source] = min(2.0, current * 1.2)

        self.weight_engine._save_weights(self.weight_engine.current_weights)

        return {
            "emergency_sources": emergency_sources,
            "weight_adjustments": len(emergency_sources),
            "response_time": 15,  # 分钟
        }

    def _collect_performance_data(self, window_size: int) -> Dict:
        """收集性能数据"""
        # 这里应该从数据库获取实际的性能数据
        # 暂时返回模拟数据
        return {}

    def _collect_policy_historical_data(self, days: int) -> pd.DataFrame:
        """收集政策历史数据"""
        # 这里应该从数据库获取实际的历史数据
        # 暂时返回空DataFrame
        return pd.DataFrame()

    async def start_scheduler(self):
        """启动调度器"""
        if self.is_running:
            return

        self.is_running = True
        self.scheduler_thread = threading.Thread(target=self._scheduler_loop, daemon=True)
        self.scheduler_thread.start()

        # 启动资金行为事件监控
        if self.fund_integration:
            await self.fund_integration.start_event_monitoring()

        logger.info("训练调度器已启动")

    async def stop_scheduler(self):
        """停止调度器"""
        self.is_running = False
        if self.scheduler_thread:
            self.scheduler_thread.join(timeout=5)

        logger.info("训练调度器已停止")

    def _scheduler_loop(self):
        """调度器主循环"""
        while self.is_running:
            try:
                # 检查是否有任务可执行
                if len(self.running_tasks) < self.max_concurrent and self.task_queue:
                    task = heapq.heappop(self.task_queue)

                    # 检查依赖
                    if self._check_dependencies(task):
                        # 启动任务
                        self.running_tasks[task.task_id] = task

                        # 使用asyncio创建任务
                        asyncio.create_task(self._run_task_async(task))
                    else:
                        # 依赖未满足，重新入队
                        heapq.heappush(self.task_queue, task)

                time.sleep(1)  # 每秒检查一次

            except Exception as e:
                logger.error(f"调度器错误: {e}")
                time.sleep(5)

    async def _run_task_async(self, task: TrainingTask):
        """异步运行任务"""
        try:
            result = await self.execute_task(task)

            # 更新状态
            self.running_tasks.pop(task.task_id, None)
            self.completed_tasks[task.task_id] = result

            # 保存结果
            await self._save_task_result(task, result)

            # 任务完成后检查依赖
            self._check_pending_tasks(task.task_id)

        except Exception as e:
            logger.error(f"任务执行错误: {task.task_id}, {e}")
            self.running_tasks.pop(task.task_id, None)

    async def _save_task_result(self, task: TrainingTask, result: TrainingResult):
        """保存任务结果"""
        result_file = Path("models/training_results") / f"{task.task_id}.json"
        result_file.parent.mkdir(parents=True, exist_ok=True)

        try:
            result_data = {
                "task_id": result.task_id,
                "success": result.success,
                "metrics": result.metrics,
                "execution_time": result.execution_time.total_seconds(),
                "error_message": result.error_message,
                "timestamp": datetime.now().isoformat(),
            }

            with open(result_file, "w", encoding="utf-8") as f:
                json.dump(result_data, f, ensure_ascii=False, indent=2)

        except Exception as e:
            logger.error(f"结果保存失败: {e}")

    def get_status(self) -> Dict:
        """获取调度器状态"""
        return {
            "is_running": self.is_running,
            "queued_tasks": len(self.task_queue),
            "running_tasks": len(self.running_tasks),
            "completed_tasks": len(self.completed_tasks),
            "next_tasks": [
                {
                    "task_id": task.task_id,
                    "type": task.training_type.value,
                    "priority": task.priority.name,
                    "trigger_time": task.trigger_time.isoformat(),
                }
                for task in list(self.task_queue)[:5]  # 前5个任务
            ],
        }

    def get_training_history(self, days: int = 7) -> List[Dict]:
        """获取训练历史"""
        history = []
        results_dir = Path("models/training_results")

        if results_dir.exists():
            cutoff_date = datetime.now() - timedelta(days=days)

            for file in results_dir.glob("*.json"):
                try:
                    with open(file, encoding="utf-8") as f:
                        data = json.load(f)

                    task_time = datetime.fromisoformat(data["timestamp"])
                    if task_time >= cutoff_date:
                        history.append(data)

                except Exception as e:
                    logger.warning(f"读取历史结果失败: {file}, {e}")

        return sorted(history, key=lambda x: x["timestamp"], reverse=True)


# 使用示例和测试函数
def demo_training_coordinator():
    """演示训练协调器"""
    coordinator = TrainingCoordinator()

    # 调度定期训练
    coordinator.schedule_regular_training()

    # 启动调度器
    coordinator.start_scheduler()

    # 模拟紧急训练
    coordinator.trigger_emergency_training({"sources": ["央行", "新华社"], "event_type": "降准", "urgency": "high"})

    # 等待任务完成
    time.sleep(2)

    # 查看状态
    status = coordinator.get_status()
    print("调度器状态:")
    print(json.dumps(status, ensure_ascii=False, indent=2))

    return coordinator


if __name__ == "__main__":
    coordinator = demo_training_coordinator()
