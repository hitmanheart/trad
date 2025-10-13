"""统一训练服务编排器

提供统一的训练服务入口，支持：
- 训练引擎注册和管理
- 训练流水线执行
- 批量训练支持
- DI 容器集成
- 优雅的错误处理和回滚机制

基于 shengji-1.md Phase 3 Step 3.1 设计要求实现
"""

from __future__ import annotations

import asyncio
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any

from contracts.training_contracts import TrainingConfig, TrainingResult
from contracts.training_orchestrator_schema import (
    TrainingTaskConfig,
    TrainingTaskResult,
    TrainingTaskStatus,
    TrainingTaskType,
)
from share.governance import ServiceGovernanceBase
from strategies.ai_traders.unified_training_engine import UnifiedTrainingEngine
from zcore.training.training_evaluator import TrainingEvaluator
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


class TrainingEngineRegistry:
    """训练引擎注册表"""

    def __init__(self):
        self._engines: dict[str, UnifiedTrainingEngine] = {}
        self._engine_configs: dict[str, dict[str, Any]] = {}

    def register_engine(
        self,
        trader_type: str,
        engine: UnifiedTrainingEngine,
        config: dict[str, Any] | None = None,
    ) -> None:
        """注册训练引擎"""
        if not isinstance(engine, UnifiedTrainingEngine):
            raise TypeError(f"引擎必须是 UnifiedTrainingEngine 类型，实际类型: {type(engine)}")

        self._engines[trader_type] = engine
        self._engine_configs[trader_type] = config or {}
        logger.info(f"训练引擎已注册: {trader_type}")

    def get_engine(self, trader_type: str) -> UnifiedTrainingEngine:
        """获取训练引擎"""
        if trader_type not in self._engines:
            raise ValueError(f"未找到训练引擎: {trader_type}")
        return self._engines[trader_type]

    def list_engines(self) -> list[str]:
        """列出所有已注册的引擎"""
        return list(self._engines.keys())

    def unregister_engine(self, trader_type: str) -> bool:
        """注销训练引擎"""
        if trader_type in self._engines:
            del self._engines[trader_type]
            self._engine_configs.pop(trader_type, None)
            logger.info(f"训练引擎已注销: {trader_type}")
            return True
        return False


class TrainingPipelineExecutor:
    """训练流水线执行器"""

    def __init__(self, registry: TrainingEngineRegistry, evaluator: TrainingEvaluator):
        self.registry = registry
        self.evaluator = evaluator
        self._active_tasks: dict[str, TrainingTaskResult] = {}

    async def execute_training(self, trader_type: str, **kwargs) -> TrainingResult:
        """执行单个训练任务"""
        try:
            # 获取训练引擎
            engine = self.registry.get_engine(trader_type)

            # 生成任务ID
            task_id = kwargs.get("task_id", f"training_{trader_type}_{uuid.uuid4().hex[:8]}")

            # 创建任务结果记录
            task_result = TrainingTaskResult(
                task_id=task_id,
                status=TrainingTaskStatus.RUNNING,
                config=TrainingTaskConfig(
                    task_id=task_id,
                    task_type=TrainingTaskType.SINGLE_TRAINING,
                    trader_type=trader_type,
                    config_params=kwargs,
                ),
                created_at=datetime.now(),
                started_at=datetime.now(),
            )

            self._active_tasks[task_id] = task_result

            logger.info(f"开始执行训练: {trader_type}, 任务ID: {task_id}")

            # 执行训练
            training_result = engine.train(**kwargs)

            # 更新任务状态
            if training_result.success:
                task_result.status = TrainingTaskStatus.COMPLETED
                task_result.result = {
                    "model": training_result.model,
                    "metrics": training_result.metrics,
                    "training_history": training_result.training_history,
                }
                logger.info(f"训练完成: {trader_type}, 任务ID: {task_id}")
            else:
                task_result.status = TrainingTaskStatus.FAILED
                task_result.error_message = training_result.error_message
                logger.error(
                    f"训练失败: {trader_type}, 任务ID: {task_id}, "
                    f"错误: {training_result.error_message}",
                )

            task_result.completed_at = datetime.now()

            return training_result

        except Exception as e:
            error_msg = f"训练执行异常: {trader_type}, 错误: {e!s}"
            logger.error(error_msg, exc_info=True)

            # 更新任务状态
            if task_id in self._active_tasks:
                self._active_tasks[task_id].status = TrainingTaskStatus.FAILED
                self._active_tasks[task_id].error_message = error_msg
                self._active_tasks[task_id].completed_at = datetime.now()

            return TrainingResult(
                success=False,
                error_message=error_msg,
                model=None,
                metrics={},
                training_history={},
            )

    def get_task_status(self, task_id: str) -> TrainingTaskResult | None:
        """获取任务状态"""
        return self._active_tasks.get(task_id)

    def list_active_tasks(self) -> list[TrainingTaskResult]:
        """列出活跃任务"""
        return list(self._active_tasks.values())


class TrainingOrchestrator(ServiceGovernanceBase):
    """统一训练服务编排器
    
    提供统一的训练服务入口，支持：
    - 训练引擎注册和管理
    - 单个和批量训练执行
    - 异步训练支持
    - 错误处理和回滚机制
    """

    def __init__(self, config_manager=None):
        super().__init__("training_orchestrator", config_manager)

        # 初始化核心组件
        self.registry = TrainingEngineRegistry()
        self.evaluator = TrainingEvaluator()
        self.executor = TrainingPipelineExecutor(self.registry, self.evaluator)

        # 线程池配置
        # 使用 UnifiedConfigManagerV2 的正确方法获取配置
        config = self.config_manager.get_config()
        max_workers = getattr(config.training, "max_workers", 4)
        self.thread_pool = ThreadPoolExecutor(max_workers=max_workers)

        logger.info(f"训练编排器初始化完成，最大工作线程数: {max_workers}")

    def register_training_engine(
        self,
        trader_type: str,
        engine: UnifiedTrainingEngine,
        config: dict[str, Any] | None = None,
    ) -> None:
        """注册训练引擎
        
        Args:
            trader_type: 交易者类型标识
            engine: 统一训练引擎实例
            config: 引擎配置参数

        """
        try:
            self.registry.register_engine(trader_type, engine, config)

            # 审计日志
            self.logger.info(
                f"训练引擎注册成功: {trader_type}",
                extra={
                    "trace_id": self._generate_trace_id(),
                    "trader_type": trader_type,
                    "engine_class": engine.__class__.__name__,
                    "stage": "register_engine",
                },
            )

        except Exception as e:
            error_msg = f"训练引擎注册失败: {trader_type}, 错误: {e!s}"
            self.logger.error(error_msg, exc_info=True)
            raise RuntimeError(error_msg) from e

    def execute_training_pipeline(self, trader_type: str, **kwargs) -> TrainingResult:
        """执行训练流水线
        
        Args:
            trader_type: 交易者类型
            **kwargs: 训练参数
            
        Returns:
            TrainingResult: 训练结果

        """
        trace_id = self._generate_trace_id()

        try:
            self.logger.info(
                f"开始执行训练流水线: {trader_type}",
                extra={
                    "trace_id": trace_id,
                    "trader_type": trader_type,
                    "stage": "execute_training_pipeline",
                },
            )

            # 验证引擎是否已注册
            if trader_type not in self.registry.list_engines():
                raise ValueError(f"未注册的交易者类型: {trader_type}")

            # 执行训练
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                result = loop.run_until_complete(
                    self.executor.execute_training(trader_type, trace_id=trace_id, **kwargs),
                )
            finally:
                loop.close()

            # 审计日志
            self.logger.info(
                f"训练流水线执行完成: {trader_type}, 成功: {result.success}",
                extra={
                    "trace_id": trace_id,
                    "trader_type": trader_type,
                    "success": result.success,
                    "stage": "execute_training_pipeline",
                },
            )

            return result

        except Exception as e:
            error_msg = f"训练流水线执行失败: {trader_type}, 错误: {e!s}"
            self.logger.error(
                error_msg,
                extra={
                    "trace_id": trace_id,
                    "trader_type": trader_type,
                    "stage": "execute_training_pipeline",
                },
                exc_info=True,
            )

            return TrainingResult(
                success=False,
                error_message=error_msg,
                model=None,
                metrics={},
                training_history={},
            )

    def batch_training(self, training_configs: list[TrainingConfig]) -> list[TrainingResult]:
        """批量训练执行
        
        Args:
            training_configs: 训练配置列表
            
        Returns:
            List[TrainingResult]: 训练结果列表

        """
        trace_id = self._generate_trace_id()

        try:
            self.logger.info(
                f"开始批量训练: {len(training_configs)} 个任务",
                extra={
                    "trace_id": trace_id,
                    "task_count": len(training_configs),
                    "stage": "batch_training",
                },
            )

            results = []

            # 提交所有训练任务到线程池
            future_to_config = {}
            for config in training_configs:
                future = self.thread_pool.submit(
                    self._execute_single_training,
                    config.trader_type,
                    trace_id,
                    **config.config_params,
                )
                future_to_config[future] = config

            # 收集结果
            for future in as_completed(future_to_config):
                config = future_to_config[future]
                try:
                    result = future.result()
                    results.append(result)

                    self.logger.debug(
                        f"批量训练任务完成: {config.trader_type}, 成功: {result.success}",
                        extra={
                            "trace_id": trace_id,
                            "trader_type": config.trader_type,
                            "success": result.success,
                        },
                    )

                except Exception as e:
                    error_msg = f"批量训练任务失败: {config.trader_type}, 错误: {e!s}"
                    self.logger.error(error_msg, exc_info=True)

                    results.append(TrainingResult(
                        success=False,
                        error_message=error_msg,
                        model=None,
                        metrics={},
                        training_history={},
                    ))

            # 统计结果
            success_count = sum(1 for r in results if r.success)
            self.logger.info(
                f"批量训练完成: 成功 {success_count}/{len(results)}",
                extra={
                    "trace_id": trace_id,
                    "success_count": success_count,
                    "total_count": len(results),
                    "stage": "batch_training",
                },
            )

            return results

        except Exception as e:
            error_msg = f"批量训练执行失败: {e!s}"
            self.logger.error(
                error_msg,
                extra={"trace_id": trace_id, "stage": "batch_training"},
                exc_info=True,
            )

            # 返回失败结果
            return [
                TrainingResult(
                    success=False,
                    error_message=error_msg,
                    model=None,
                    metrics={},
                    training_history={},
                )
                for _ in training_configs
            ]

    def _execute_single_training(self, trader_type: str, trace_id: str, **kwargs) -> TrainingResult:
        """执行单个训练任务（线程池使用）"""
        try:
            # 在新的事件循环中执行异步训练
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                return loop.run_until_complete(
                    self.executor.execute_training(trader_type, trace_id=trace_id, **kwargs),
                )
            finally:
                loop.close()

        except Exception as e:
            error_msg = f"单个训练任务执行失败: {trader_type}, 错误: {e!s}"
            logger.error(error_msg, exc_info=True)

            return TrainingResult(
                success=False,
                error_message=error_msg,
                model=None,
                metrics={},
                training_history={},
            )

    def get_registered_engines(self) -> list[str]:
        """获取已注册的训练引擎列表"""
        return self.registry.list_engines()

    def unregister_training_engine(self, trader_type: str) -> bool:
        """注销训练引擎"""
        try:
            result = self.registry.unregister_engine(trader_type)

            if result:
                self.logger.info(
                    f"训练引擎注销成功: {trader_type}",
                    extra={
                        "trace_id": self._generate_trace_id(),
                        "trader_type": trader_type,
                        "stage": "unregister_engine",
                    },
                )

            return result

        except Exception as e:
            self.logger.error(f"训练引擎注销失败: {trader_type}, 错误: {e!s}", exc_info=True)
            return False

    def get_orchestrator_status(self) -> dict[str, Any]:
        """获取编排器状态"""
        return {
            "service_name": self.service_name,
            "registered_engines": self.registry.list_engines(),
            "active_tasks": len(self.executor.list_active_tasks()),
            "thread_pool_active": self.thread_pool._threads,
            "service_start_time": (
                self._service_start_time.isoformat()
                if hasattr(self, "_service_start_time")
                else None
            ),
        }

    def shutdown(self) -> None:
        """优雅关闭编排器"""
        try:
            self.logger.info("开始关闭训练编排器")

            # 关闭线程池
            self.thread_pool.shutdown(wait=True)

            self.logger.info("训练编排器已关闭")

        except Exception as e:
            self.logger.error(f"关闭训练编排器时发生错误: {e!s}", exc_info=True)

    def _perform_health_check(self) -> dict[str, Any]:
        """执行训练编排器健康检查"""
        try:
            # 检查线程池状态
            thread_pool_healthy = not self.thread_pool._shutdown

            # 检查注册的引擎数量
            registered_engines = len(self.registry.list_engines())

            # 检查评估器状态
            evaluator_healthy = hasattr(self.evaluator, "logger")

            # 检查执行器状态
            executor_healthy = hasattr(self.executor, "registry")

            overall_healthy = all([
                thread_pool_healthy,
                evaluator_healthy,
                executor_healthy,
            ])

            return {
                "status": "healthy" if overall_healthy else "degraded",
                "thread_pool_active": thread_pool_healthy,
                "registered_engines_count": registered_engines,
                "evaluator_status": "healthy" if evaluator_healthy else "unhealthy",
                "executor_status": "healthy" if executor_healthy else "unhealthy",
                "last_check_time": datetime.now().isoformat(),
            }

        except Exception as e:
            return {
                "status": "unhealthy",
                "error": str(e),
                "last_check_time": datetime.now().isoformat(),
            }

    def _perform_shutdown(self):
        """执行训练编排器关闭逻辑"""
        try:
            self.logger.info("执行训练编排器关闭流程")

            # 关闭线程池
            if hasattr(self, "thread_pool") and self.thread_pool:
                self.thread_pool.shutdown(wait=True)
                self.logger.info("线程池已关闭")

            # 清理注册的引擎
            if hasattr(self, "registry") and self.registry:
                engines = self.registry.list_engines()
                for engine_type in engines:
                    self.registry.unregister_engine(engine_type)
                self.logger.info(f"已清理 {len(engines)} 个注册的训练引擎")

            self.logger.info("训练编排器关闭完成")

        except Exception as e:
            self.logger.error(f"关闭训练编排器时发生错误: {e!s}", exc_info=True)
            raise

    def _generate_trace_id(self) -> str:
        """生成追踪ID"""
        return f"training_orchestrator_{uuid.uuid4().hex[:12]}"

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.shutdown()
