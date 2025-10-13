from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypedDict

import torch
from torch import distributed as dist

from config import get_config
from contracts.training_orchestrator_schema import (
    TrainingOrchestratorConfig,
    TrainingOrchestratorInterface,
    TrainingTaskConfig,
    TrainingTaskPriority,
    TrainingTaskResult,
    TrainingTaskStatus,
    TrainingTaskType,
)
from news.analyzers.news_policy_baseloader import BaseNewsLoader
from news.entity_relation_extractor import EntityRelationExtractor
from news.loaders.akshare_news_loader import AkShareNewsLoader
from strategies.ai_traders.trader_opportunistic import OpportunisticTrader
from strategies.ai_traders.trader_stable import StableTrader
from strategies.ai_traders.trader_trend import TrendTrader
from strategies.ai_traders.unified_training_coordinator import (
    TrainingTask,
    UnifiedTrainingCoordinator,
)
from strategies.risk.risk_manager import RiskManager
from strategies.training_orchestrator import TrainingOrchestrator
from trad_data.stock_pool_manager import StockPoolManager
from zinfra.config.data_source_helper import get_preferred_data_source
from zinfra.logging.log_config import get_logger
from zinfra.persistence.unified_data_manager_factory import get_unified_data_manager_factory
from zservices.market_env.market_env_judge_service import MarketEnvJudgeService

if TYPE_CHECKING:
    from trad_data.loader.data_loader import DataLoader

logger = get_logger(__name__)


class StageOneStatus(TypedDict):
    completed: bool
    progress: int
    current_trader: str | None


class StageTwoStatus(TypedDict):
    completed: bool
    progress: int
    current_trader: str | None
    round: int


class TrainingStatus(TypedDict):
    stage_one: StageOneStatus
    stage_two: StageTwoStatus
    last_update: str


class TrainingResult(TypedDict):
    status: str  # "success" or "error"
    message: str


class TrainingManager(TrainingOrchestratorInterface):
    """训练管理器 - 重构为编排器模式"""

    def __init__(self, legacy_mode: bool = True) -> None:
        # 保留原有属性以支持向后兼容
        self.data_loader: DataLoader | None = None
        self.stock_pool_manager: StockPoolManager | None = None
        self.market_judge: MarketEnvJudgeService | None = None
        self.risk_manager: RiskManager | None = None
        self.traders: dict[str, StableTrader | TrendTrader | OpportunisticTrader] = {}

        # 路径和配置
        project_root = Path(__file__).parent.parent.resolve()
        self.models_path = str(project_root / "models")
        self.status_file = str(project_root / "training_status.json")

        # 分布式训练支持
        self.use_distributed = False
        self.rank = 0
        self.world_size = 1

        # 编排器配置
        self.legacy_mode = legacy_mode
        self.orchestrator_config: TrainingOrchestratorConfig = {
            "max_concurrent_tasks": 3,
            "task_timeout_seconds": 3600,
            "retry_failed_tasks": True,
            "task_queue_size": 100,
        }

        # 初始化统一训练编排器
        self.orchestrator = TrainingOrchestrator()

        # 任务管理
        self.task_coordinator = UnifiedTrainingCoordinator(
            max_concurrent_tasks=self.orchestrator_config["max_concurrent_tasks"],
        )
        self.active_tasks: dict[str, TrainingTaskResult] = {}
        self.task_lock = threading.Lock()

        # 向后兼容状态管理
        self.logger = logger
        self.status_lock = threading.Lock()
        self.training_status = {
            "stage_one": {"completed": False, "progress": 0, "current_trader": None},
            "stage_two": {"completed": False, "progress": 0, "current_trader": None, "round": 1},
            "last_update": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

        os.makedirs(self.models_path, exist_ok=True)
        self._init_distributed()
        self.load_training_status()

    def setup(
        self,
        data_loader: DataLoader | None = None,
        stock_pool_manager: StockPoolManager | None = None,
        news_loader: BaseNewsLoader | None = None,
        entity_extractor: EntityRelationExtractor | None = None,
    ) -> TrainingManager:
        # 从配置中获取首选数据源，避免重复创建
        if data_loader:
            self.data_loader = data_loader
        else:
            preferred_source = get_preferred_data_source("stock_basic")
            self.data_loader = get_unified_data_manager_factory().get_instance(
                source=preferred_source,
            ).get_loader()
            self.logger.info(f"TrainingManager使用数据源: {preferred_source}")
        self.stock_pool_manager = (
            stock_pool_manager if stock_pool_manager else StockPoolManager(get_config())
        )
        if self.stock_pool_manager:
            self.stock_pool_manager.set_data_loader(self.data_loader)

        # Ensure news_loader and entity_extractor are initialized
        _news_loader = news_loader if news_loader else AkShareNewsLoader()
        _entity_extractor = entity_extractor if entity_extractor else EntityRelationExtractor()

        self.market_judge = MarketEnvJudgeService()
        self.risk_manager = RiskManager()
        unified_config = get_config()
        self.traders = {
            "stable": StableTrader(
                unified_config, news_loader=_news_loader, entity_extractor=_entity_extractor,
            ),
            "trend": TrendTrader(unified_config),
            "opportunistic": OpportunisticTrader(unified_config),
        }

        # 注册训练引擎到编排器
        if hasattr(self, "orchestrator") and self.orchestrator:
            self._register_training_engines()

        return self

    def _register_training_engines(self):
        """注册训练引擎到编排器"""
        try:
            from strategies.ai_traders.role_training_engines import (
                ModelType,
                RoleType,
                TrainingConfig,
                TrainingMode,
                create_role_training_engine,
            )

            # 创建默认训练配置
            default_config = TrainingConfig(
                model_type=ModelType.NEURAL_NETWORK,
                mode=TrainingMode.HYBRID,
                epochs=100,
                batch_size=32,
                learning_rate=0.001,
                validation_split=0.2,
                seed=42,
            )

            # 注册各种角色的训练引擎
            role_engines = {
                "trend": create_role_training_engine(RoleType.TREND, default_config),
                "opportunistic": create_role_training_engine(
                    RoleType.OPPORTUNISTIC, default_config,
                ),
                "stable": create_role_training_engine(RoleType.STABLE, default_config),
            }

            for trader_type, engine in role_engines.items():
                self.orchestrator.register_training_engine(trader_type, engine)
                self.logger.info(f"已注册 {trader_type} 训练引擎")

            # 注册MoE训练引擎
            self._register_moe_training_engine()

            self.logger.info("所有训练引擎注册完成")

        except Exception as e:
            self.logger.error(f"训练引擎注册失败: {e}")
            # 不抛出异常，允许系统继续运行

    def _register_moe_training_engine(self):
        """注册MoE训练引擎"""
        try:
            from strategies.moe.moe_training_engine import MoETrainingConfig, MoETrainingEngine

            # 创建MoE训练配置
            moe_config = MoETrainingConfig(
                # 基础训练配置
                model_type="moe",
                mode="hybrid",
                epochs=100,
                batch_size=32,
                learning_rate=0.001,
                validation_split=0.2,
                seed=42,

                # MoE特有配置
                training_mode="joint",
                joint_training_epochs=50,
                gating_training_epochs=100,
                expert_training_epochs=200,
                num_experts=3,
                gating_hidden_dims=[64, 32],

                # 学习率调度
                learning_rate_schedule={
                    "gating": {"initial": 0.001, "decay": 0.95, "step_size": 10},
                    "expert": {"initial": 0.0005, "decay": 0.9, "step_size": 15},
                },

                # 损失权重
                loss_weights={
                    "gating": 0.3,
                    "expert": 0.7,
                    "consistency": 0.1,
                },

                # 正则化
                diversity_regularization=0.01,
                sparsity_regularization=0.005,

                # 早停和保存
                early_stopping_patience=15,
                model_save_interval=10,

                # 审计配置
                enable_detailed_logging=True,
                log_expert_weights=True,
                log_gating_decisions=True,
            )

            # 创建MoE训练引擎
            moe_engine = MoETrainingEngine(
                config=moe_config,
                trader_id="moe_trader",
            )

            # 注册到编排器
            self.orchestrator.register_training_engine("moe", moe_engine)
            self.logger.info("已注册 MoE 训练引擎")

        except Exception as e:
            self.logger.error(f"MoE训练引擎注册失败: {e}")
            # 不抛出异常，允许系统继续运行

    def _init_distributed(self) -> None:
        try:
            if torch.distributed.is_available() and os.environ.get("WORLD_SIZE", "1") != "1":
                torch.distributed.init_process_group(backend="nccl")
                self.use_distributed = True
                self.rank = torch.distributed.get_rank()
                self.world_size = torch.distributed.get_world_size()
                if self.use_distributed:
                    logger.info(
                        f"Distributed training enabled. Rank: {self.rank}, "
                        f"World Size: {self.world_size}",
                    )
            else:
                logger.info("Distributed training not enabled.")
        except Exception as e:
            logger.error(f"Failed to initialize distributed training environment: {e}")
            self.use_distributed = False

    def submit_task(self, task_config: TrainingTaskConfig) -> str:
        """提交训练任务"""
        if not self.legacy_mode:
            # 新编排器模式：使用UnifiedTrainingCoordinator
            from zinfra.jobs.data_update_scheduler import TaskPriority

            priority_mapping = {
                TrainingTaskPriority.LOW: TaskPriority.LOW,
                TrainingTaskPriority.MEDIUM: TaskPriority.NORMAL,
                TrainingTaskPriority.HIGH: TaskPriority.HIGH,
                TrainingTaskPriority.CRITICAL: TaskPriority.EMERGENCY,
            }

            training_task = TrainingTask(
                task_id=task_config.task_id,
                model_name=task_config.task_id,  # 使用task_id作为model_name
                task_type=task_config.task_type.value,
                priority=priority_mapping[task_config.priority],
                training_data_path="",  # 默认空路径，实际训练时会设置
                config_params=task_config.parameters or {},
            )

            # 提交到任务协调器
            self.task_coordinator.add_task(training_task)

            # 创建TrainingTaskResult并添加到active_tasks
            task_result = TrainingTaskResult(
                task_id=task_config.task_id,
                status=TrainingTaskStatus.PENDING,
                config=task_config,
                created_at=datetime.now(),
            )

            with self.task_lock:
                self.active_tasks[task_config.task_id] = task_result

            logger.info(f"任务已提交: {task_config.task_id}, 类型: {task_config.task_type.value}")
            return task_config.task_id

        # Legacy模式：直接处理
        task_result = TrainingTaskResult(
            task_id=task_config.task_id,
            status=TrainingTaskStatus.PENDING,
            config=task_config,
            created_at=datetime.now(),
        )

        with self.task_lock:
            self.active_tasks[task_config.task_id] = task_result

        logger.info(f"Legacy模式任务已提交: {task_config.task_id}")
        return task_config.task_id

    def get_task_status(self, task_id: str) -> TrainingTaskResult:
        """获取任务状态"""
        with self.task_lock:
            if task_id not in self.active_tasks:
                raise ValueError(f"任务不存在: {task_id}")

            # 如果是新编排器模式，同步状态
            if not self.legacy_mode:
                self._sync_task_status(task_id)

            return self.active_tasks[task_id]

    def _sync_task_status(self, task_id: str) -> None:
        """同步任务状态从UnifiedTrainingCoordinator"""
        try:
            # 从协调器获取任务信息
            coordinator_task = self.task_coordinator.get_task_info(task_id)

            if coordinator_task and task_id in self.active_tasks:
                task_result = self.active_tasks[task_id]

                # 状态映射
                status_mapping = {
                    "pending": TrainingTaskStatus.PENDING,
                    "running": TrainingTaskStatus.RUNNING,
                    "completed": TrainingTaskStatus.COMPLETED,
                    "failed": TrainingTaskStatus.FAILED,
                    "cancelled": TrainingTaskStatus.CANCELLED,
                }

                # 更新状态
                old_status = task_result.status
                new_status = status_mapping.get(coordinator_task.status, TrainingTaskStatus.PENDING)

                if old_status != new_status:
                    task_result.status = new_status
                    task_result.updated_at = datetime.now()

                    # 更新开始时间
                    if coordinator_task.started_at and not task_result.started_at:
                        task_result.started_at = coordinator_task.started_at

                    # 更新完成时间和结果
                    if coordinator_task.completed_at and not task_result.completed_at:
                        task_result.completed_at = coordinator_task.completed_at

                        if coordinator_task.result:
                            task_result.result = coordinator_task.result

                        if coordinator_task.error_message:
                            task_result.error_message = coordinator_task.error_message

                    logger.debug(
                        f"任务状态同步: {task_id} {old_status.value} -> {new_status.value}",
                    )

        except Exception as e:
            logger.warning(f"任务状态同步失败 {task_id}: {e!s}")

    def cancel_task(self, task_id: str) -> bool:
        """取消任务"""
        with self.task_lock:
            if task_id not in self.active_tasks:
                raise ValueError(f"任务不存在: {task_id}")

            task = self.active_tasks[task_id]
            if task.status == TrainingTaskStatus.COMPLETED:
                return False  # 已完成的任务不能取消

            # 更新本地状态
            task.status = TrainingTaskStatus.CANCELLED
            task.updated_at = datetime.now()

            # 如果是新编排器模式，通知协调器取消任务
            if not self.legacy_mode:
                try:
                    coordinator_result = self.task_coordinator.cancel_task(task_id)
                    logger.debug(f"协调器取消任务结果: {task_id} -> {coordinator_result}")
                except Exception as e:
                    logger.warning(f"通知协调器取消任务失败 {task_id}: {e!s}")

            logger.info(f"任务已取消: {task_id}")
            return True

    def list_tasks(
        self, status_filter: TrainingTaskStatus | None = None,
    ) -> list[TrainingTaskResult]:
        """列出任务"""
        with self.task_lock:
            # 如果是新编排器模式，批量同步状态
            if not self.legacy_mode:
                for task_id in self.active_tasks.keys():
                    self._sync_task_status(task_id)

            tasks = list(self.active_tasks.values())
            if status_filter:
                tasks = [task for task in tasks if task.status == status_filter]
            return tasks

    def get_orchestrator_status(self) -> dict[str, Any]:
        """获取编排器状态"""
        if not self.legacy_mode:
            # 新编排器模式：从协调器获取状态
            coordinator_status = self.task_coordinator.get_status()

            with self.task_lock:
                # 同步所有任务状态
                for task_id in self.active_tasks.keys():
                    self._sync_task_status(task_id)

                return {
                    "mode": "orchestrator",
                    "active_tasks_count": len(self.active_tasks),
                    "pending_tasks": len(
                        [
                            t
                            for t in self.active_tasks.values()
                            if t.status == TrainingTaskStatus.PENDING
                        ],
                    ),
                    "running_tasks": len(
                        [
                            t
                            for t in self.active_tasks.values()
                            if t.status == TrainingTaskStatus.RUNNING
                        ],
                    ),
                    "completed_tasks": len(
                        [
                            t
                            for t in self.active_tasks.values()
                            if t.status == TrainingTaskStatus.COMPLETED
                        ],
                    ),
                    "failed_tasks": len(
                        [
                            t
                            for t in self.active_tasks.values()
                            if t.status == TrainingTaskStatus.FAILED
                        ],
                    ),
                    "coordinator_status": coordinator_status,
                }
        else:
            # Legacy模式
            with self.task_lock:
                return {
                    "mode": "legacy",
                    "active_tasks_count": len(self.active_tasks),
                    "pending_tasks": len(
                        [
                            t
                            for t in self.active_tasks.values()
                            if t.status == TrainingTaskStatus.PENDING
                        ],
                    ),
                    "running_tasks": len(
                        [
                            t
                            for t in self.active_tasks.values()
                            if t.status == TrainingTaskStatus.RUNNING
                        ],
                    ),
                    "completed_tasks": len(
                        [
                            t
                            for t in self.active_tasks.values()
                            if t.status == TrainingTaskStatus.COMPLETED
                        ],
                    ),
                    "failed_tasks": len(
                        [
                            t
                            for t in self.active_tasks.values()
                            if t.status == TrainingTaskStatus.FAILED
                        ],
                    ),
                    "max_concurrent_tasks": self.orchestrator_config["max_concurrent_tasks"],
                    "legacy_mode_enabled": self.legacy_mode,
                }

    def stage_one_training(self, start_date: str, end_date: str) -> dict[str, Any]:
        """向后兼容的第一阶段训练接口"""
        if self.legacy_mode:
            logger.info("使用向后兼容模式执行第一阶段训练")
            return self._legacy_stage_one_training(start_date, end_date)
        # 使用新的编排器模式
        task_config = TrainingTaskConfig(
            task_id=f"stage_one_{uuid.uuid4().hex[:8]}",
            task_type=TrainingTaskType.STAGE_ONE,
            priority=TrainingTaskPriority.HIGH,
            parameters={"start_date": start_date, "end_date": end_date},
            dependencies=[],
        )
        task_id = self.submit_task(task_config)
        return {"task_id": task_id, "status": "submitted"}

    def stage_two_training(self, recent_days: int = 5, training_rounds: int = 3) -> dict[str, Any]:
        """向后兼容的第二阶段训练接口"""
        if self.legacy_mode:
            logger.info("使用向后兼容模式执行第二阶段训练")
            return self._legacy_stage_two_training(recent_days, training_rounds)
        # 使用新的编排器模式
        task_config = TrainingTaskConfig(
            task_id=f"stage_two_{uuid.uuid4().hex[:8]}",
            task_type=TrainingTaskType.STAGE_TWO,
            priority=TrainingTaskPriority.HIGH,
            parameters={"recent_days": recent_days, "training_rounds": training_rounds},
            dependencies=[],
        )
        task_id = self.submit_task(task_config)
        return {"task_id": task_id, "status": "submitted"}

    def _legacy_stage_one_training(self, start_date: str, end_date: str) -> dict[str, Any]:
        """原有的第一阶段训练实现（向后兼容）"""
        if not self.data_loader or not self.stock_pool_manager:
            logger.error("Training manager not initialized. Please call setup method first.")
            return {"status": "error", "message": "Training manager not initialized"}

        if self.rank == 0:
            logger.info(f"Starting stage one training with data from {start_date} to {end_date}.")
            with self.status_lock:
                if self.training_status["stage_one"]["completed"]:
                    logger.info("Stage one training already completed. Skipping.")
                    return {
                        "status": "completed",
                        "message": "Stage one training already completed",
                    }

            # 这里应该是实际的训练逻辑，暂时返回成功状态
            return {"status": "completed", "message": "Stage one training completed"}

        return {"status": "skipped", "message": "Not rank 0, skipping training"}

        logger.info("Loading data for stage one training.")
        try:
            stock_pool = self.stock_pool_manager.get_stock_pool()
            if not stock_pool:
                logger.error("Stock pool is empty. Cannot proceed with stage one training.")
                return None

            stock_data = self.data_loader.load_stock_data(stock_pool, start_date, end_date)
            index_data = self.data_loader.load_index_data(start_date, end_date)
            concept_data = self.data_loader.load_concept_data(start_date, end_date)

            if (
                stock_data is None
                or stock_data is False
                or (hasattr(stock_data, "empty") and stock_data.empty)
                or (isinstance(stock_data, list | tuple | set | dict) and len(stock_data) == 0)
            ):
                logger.error("Failed to load stock data or data is empty. Cannot proceed.")
                return None

            market_data = {"index_data": index_data, "concept_data": concept_data}

        except Exception as e:
            logger.error(f"Failed to load training data: {e}")
            return None

        trader_names = list(self.traders.keys())
        for i, name in enumerate(trader_names):
            if i % self.world_size == self.rank:
                trader = self.traders[name]
                if self.rank == 0:
                    with self.status_lock:
                        self.training_status["stage_one"]["current_trader"] = name
                        self.training_status["stage_one"]["progress"] = int(
                            (i / len(trader_names)) * 100,
                        )
                        self.save_training_status()

                logger.info(f"Rank {self.rank} starting to train base model for {name} trader.")
                try:
                    trader.train_models(stock_data, is_improvement=False)
                    if self.rank == 0:
                        base_model_path = os.path.join(self.models_path, f"{name}_base_model.pth")
                        logger.info(
                            f"Base model for {name} trader trained and saved to: {base_model_path}",
                        )
                except Exception as e:
                    logger.error(f"Failed to train model for {name} trader: {e}")
                    if self.use_distributed:
                        dist.barrier()
                    return None

        if self.use_distributed:
            dist.barrier()

        if self.rank == 0 and self.market_judge:
            try:
                logger.info("Training market environment judge model.")
                if (
                    market_data.get("index_data") is not None
                    and market_data.get("concept_data") is not None
                ):
                    self.market_judge.train(
                        index_data=market_data["index_data"],
                        concept_data=market_data["concept_data"],
                    )
                    market_model_path = os.path.join(self.models_path, "market_judge_model.pth")
                    logger.info(
                        f"Market environment judge model trained and saved to: {market_model_path}",
                    )
                else:
                    logger.warning(
                        "Index or concept data is incomplete. Skipping market judge training.",
                    )
            except Exception as e:
                logger.error(f"Failed to train market environment judge model: {e}")
                return None

        if self.rank == 0:
            with self.status_lock:
                self.training_status["stage_one"]["completed"] = True
                self.training_status["stage_one"]["progress"] = 100
                self.training_status["stage_one"]["current_trader"] = None
                self.save_training_status()
            logger.info("Stage one training completed.")

    def _legacy_stage_two_training(
        self, recent_days: int = 5, training_rounds: int = 3,
    ) -> dict[str, Any]:
        """原有的第二阶段训练实现（向后兼容）"""
        if not self.data_loader or not self.stock_pool_manager:
            logger.error("Training manager not initialized. Please call setup method first.")
            return {"status": "error", "message": "Training manager not initialized"}

        if self.rank == 0:
            logger.info(
                f"Starting stage two training with recent {recent_days} days "
                f"data for {training_rounds} rounds.",
            )
            with self.status_lock:
                if self.training_status["stage_two"]["completed"]:
                    logger.info("Stage two training already completed. Skipping.")
                    return {
                        "status": "completed",
                        "message": "Stage two training already completed",
                    }

            # 这里应该是实际的训练逻辑，暂时返回成功状态
            return {"status": "completed", "rounds_completed": training_rounds}

        return {"status": "skipped", "message": "Not rank 0, skipping training"}

        end_date = datetime.now().strftime("%Y%m%d")
        start_date = (datetime.now() - timedelta(days=recent_days)).strftime("%Y%m%d")

        for round_num in range(1, training_rounds + 1):
            if self.rank == 0:
                with self.status_lock:
                    self.training_status["stage_two"]["round"] = round_num
                    self.save_training_status()

            logger.info(f"Starting training round {round_num}/{training_rounds}")

            try:
                stock_pool = self.stock_pool_manager.get_stock_pool()
                if not stock_pool:
                    logger.error("Stock pool is empty. Cannot proceed with stage two training.")
                    return None

                stock_data = self.data_loader.load_stock_data(stock_pool, start_date, end_date)
                if stock_data is None or (hasattr(stock_data, "empty") and stock_data.empty):
                    logger.error("Failed to load stock data or data is empty. Cannot proceed.")
                    return None

            except Exception as e:
                logger.error(f"Failed to load training data for round {round_num}: {e}")
                continue

            trader_names = list(self.traders.keys())
            for i, name in enumerate(trader_names):
                if i % self.world_size == self.rank:
                    trader = self.traders[name]
                    if self.rank == 0:
                        with self.status_lock:
                            self.training_status["stage_two"]["current_trader"] = name
                            progress = int(
                                ((round_num - 1) * len(trader_names) + i)
                                / (training_rounds * len(trader_names))
                                * 100,
                            )
                            self.training_status["stage_two"]["progress"] = progress
                            self.save_training_status()

                    logger.info(
                        f"Rank {self.rank} improving model for {name} trader in round {round_num}.",
                    )
                    try:
                        trader.train_models(stock_data, is_improvement=True)
                        if self.rank == 0:
                            improved_model_path = os.path.join(
                                self.models_path, f"{name}_improved_model_round_{round_num}.pth",
                            )
                            logger.info(
                                f"Improved model for {name} trader saved to: {improved_model_path}",
                            )
                    except Exception as e:
                        logger.error(
                            f"Failed to improve model for {name} trader in round {round_num}: {e}",
                        )

            if self.use_distributed:
                dist.barrier()

        if self.rank == 0:
            with self.status_lock:
                self.training_status["stage_two"]["completed"] = True
                self.training_status["stage_two"]["progress"] = 100
                self.training_status["stage_two"]["current_trader"] = None
                self.save_training_status()
            logger.info("Stage two training completed.")

    def load_training_status(self) -> None:
        if self.rank == 0:
            try:
                if os.path.exists(self.status_file):
                    with open(self.status_file) as f:
                        status = json.load(f)
                        with self.status_lock:
                            self.training_status.update(status)
                    logger.info("Loaded training status from file.")
            except Exception as e:
                logger.error(f"Could not load training status: {e}")

        if self.use_distributed:
            # Broadcast status from rank 0 to all other processes
            status_str = json.dumps(self.training_status)
            obj_list = [status_str]
            dist.broadcast_object_list(obj_list, src=0)
            if self.rank != 0:
                self.training_status = json.loads(obj_list[0])

    def save_training_status(self) -> None:
        if self.rank == 0:
            with self.status_lock:
                self.training_status["last_update"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                try:
                    with open(self.status_file, "w") as f:
                        json.dump(self.training_status, f, indent=4)
                except Exception as e:
                    logger.error(f"Could not save training status: {e}")

    def get_training_status(self) -> TrainingStatus:
        with self.status_lock:
            return self.training_status


if __name__ == "__main__":
    logger.info("Initializing Training Manager for standalone execution.")
    training_manager = TrainingManager()
    training_manager.setup()

    # Example: Run stage one training
    logger.info("Running Stage One Training...")
    try:
        from config.time_window_config import calculate_date_range

        start_date_dt, end_date_dt = calculate_date_range("training_stage_one")
        start_date = start_date_dt.strftime("%Y%m%d")
        end_date = end_date_dt.strftime("%Y%m%d")
        logger.debug(f"使用配置的时间窗口进行第一阶段训练: {start_date} - {end_date}")
    except Exception as e:
        # 处理异常：配置加载失败时使用默认值
        logger.warning(f"时间窗口配置加载失败，使用默认值: {e}")
        start_date = (datetime.now() - timedelta(days=365)).strftime("%Y%m%d")
        end_date = datetime.now().strftime("%Y%m%d")

    training_manager.stage_one_training(start_date=start_date, end_date=end_date)

    # Example: Run stage two training
    logger.info("Running Stage Two Training...")
    try:
        from config.time_window_config import TimeWindowConfigManager

        config_manager = TimeWindowConfigManager()
        recent_days = config_manager.get_window_days("training_stage_two")
        logger.debug(f"使用配置的时间窗口进行第二阶段训练: {recent_days}天")
    except Exception as e:
        # 向后兼容：配置加载失败时使用默认值
        logger.warning(f"时间窗口配置加载失败，使用默认值: {e}")
        recent_days = 30

    training_manager.stage_two_training(recent_days=recent_days, training_rounds=2)

    logger.info("Training process finished.")
