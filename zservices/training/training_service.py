"""训练服务 - 训练相关服务接口

提供训练相关的服务接口，包括：
- 训练任务管理
- 训练流程控制
- 训练结果查询
- 训练配置管理
"""

import logging
from datetime import datetime
from enum import Enum
from typing import Any

from zcore.rules.governance.service_base import ServiceGovernanceBase
from zcore.training import (
    ModelSelector,
    RewardMechanism,
    TrainingCoordinator,
    TrainingEvaluator,
)
from zinfra.base.audit import generate_trace_id


class TrainingServiceStatus(Enum):
    """训练服务状态枚举"""

    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"
    ERROR = "error"


class TrainingRequest:
    """训练请求类"""

    def __init__(
        self,
        request_id: str,
        model_config: dict[str, Any],
        training_config: dict[str, Any],
        data_config: dict[str, Any] | None = None,
        evaluation_config: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ):
        self.request_id = request_id
        self.model_config = model_config
        self.training_config = training_config
        self.data_config = data_config or {}
        self.evaluation_config = evaluation_config or {}
        self.metadata = metadata or {}
        self.created_at = datetime.now()
        self.trace_id = generate_trace_id()

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            "request_id": self.request_id,
            "model_config": self.model_config,
            "training_config": self.training_config,
            "data_config": self.data_config,
            "evaluation_config": self.evaluation_config,
            "metadata": self.metadata,
            "created_at": self.created_at.isoformat(),
            "trace_id": self.trace_id,
        }


class TrainingResponse:
    """训练响应类"""

    def __init__(
        self,
        request_id: str,
        success: bool,
        message: str,
        data: dict[str, Any] | None = None,
        error_code: str | None = None,
    ):
        self.request_id = request_id
        self.success = success
        self.message = message
        self.data = data or {}
        self.error_code = error_code
        self.timestamp = datetime.now()
        self.trace_id = generate_trace_id()

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            "request_id": self.request_id,
            "success": self.success,
            "message": self.message,
            "data": self.data,
            "error_code": self.error_code,
            "timestamp": self.timestamp.isoformat(),
            "trace_id": self.trace_id,
        }


class _TrainingRequestTask:
    """将 TrainingRequest 包装为 TrainingCoordinator 可接收的 TrainingTask。"""

    def __init__(self, request: TrainingRequest):
        self._request = request
        self._progress = 0.0

    def execute(self) -> dict[str, Any]:
        return {"request": self._request.to_dict()}

    def get_progress(self) -> float:
        return float(self._progress)

    def pause(self) -> None:
        return None

    def resume(self) -> None:
        return None

    def cancel(self) -> None:
        return None


class TrainingService(ServiceGovernanceBase):
    """训练服务

    提供训练相关的服务接口，包括：
    - 训练任务的创建、启动、停止、监控
    - 训练结果的查询和管理
    - 训练配置的管理
    - 模型的评估和选择
    """

    def __init__(
        self,
        config_manager=None,
        logger: logging.Logger | None = None,
        **kwargs,
    ):
        """初始化训练服务

        Args:
            config_manager: 配置管理器
            logger: 日志记录器
            **kwargs: 其他初始化参数

        """
        super().__init__(
            service_name="training_service",
            config_manager=config_manager,
        )
        if logger is not None:
            self.logger = logger

        # 核心组件
        self._training_coordinator: TrainingCoordinator | None = None
        self._training_evaluator: TrainingEvaluator | None = None
        self._reward_mechanism: RewardMechanism | None = None
        self._model_selector: ModelSelector | None = None

        # 服务状态
        self._service_status = TrainingServiceStatus.IDLE
        self._active_requests: dict[str, TrainingRequest] = {}
        self._completed_requests: dict[str, TrainingResponse] = {}

        # 服务配置
        self._max_concurrent_trainings = self.get_config("max_concurrent_trainings", 3)
        self._default_timeout = self.get_config("default_timeout", 3600)  # 1小时
        self._enable_auto_evaluation = self.get_config("enable_auto_evaluation", True)
        self._enable_auto_selection = self.get_config("enable_auto_selection", True)

    def _initialize_service(self) -> bool:
        """初始化服务组件"""
        try:
            # 初始化训练协调器
            coordinator_config = self.get_config("training_coordinator", {})
            self._training_coordinator = TrainingCoordinator(
                config=coordinator_config,
                config_manager=self.config_manager,
                logger=self.logger,
            )

            # 初始化训练评估器
            evaluator_config = self.get_config("training_evaluator", {})
            self._training_evaluator = TrainingEvaluator(
                config=evaluator_config,
                config_manager=self.config_manager,
                logger=self.logger,
            )

            # 初始化奖励机制
            reward_config = self.get_config("reward_mechanism", {})
            self._reward_mechanism = RewardMechanism(
                config=reward_config,
                config_manager=self.config_manager,
                logger=self.logger,
            )

            # 初始化模型选择器
            selector_config = self.get_config("model_selector", {})
            self._model_selector = ModelSelector(
                config=selector_config,
                config_manager=self.config_manager,
                logger=self.logger,
            )

            self._service_status = TrainingServiceStatus.IDLE
            self.logger.info("训练服务初始化完成")
            return True

        except Exception as e:
            self._service_status = TrainingServiceStatus.ERROR
            self.logger.error(f"训练服务初始化失败: {e}")
            raise

    def start_training(
        self,
        request: TrainingRequest,
    ) -> TrainingResponse:
        """启动训练任务

        Args:
            request: 训练请求

        Returns:
            训练响应

        """
        self.logger.info(f"收到训练请求: {request.request_id}")

        try:
            # 检查服务状态
            if self._service_status == TrainingServiceStatus.ERROR:
                return TrainingResponse(
                    request_id=request.request_id,
                    success=False,
                    message="训练服务处于错误状态",
                    error_code="SERVICE_ERROR",
                )

            # 检查并发限制
            if len(self._active_requests) >= self._max_concurrent_trainings:
                return TrainingResponse(
                    request_id=request.request_id,
                    success=False,
                    message="超过最大并发训练数量限制",
                    error_code="CONCURRENT_LIMIT_EXCEEDED",
                )

            # 验证请求参数
            validation_result = self._validate_training_request(request)
            if not validation_result["valid"]:
                return TrainingResponse(
                    request_id=request.request_id,
                    success=False,
                    message=validation_result["message"],
                    error_code="INVALID_REQUEST",
                )

            # 添加到活跃请求
            self._active_requests[request.request_id] = request

            # 启动训练任务
            if self._training_coordinator:
                task_id = self._training_coordinator.submit_training_task(
                    task=_TrainingRequestTask(request),
                    task_id=request.request_id,
                    metadata=request.metadata,
                )

                if task_id:
                    self._service_status = TrainingServiceStatus.RUNNING
                    return TrainingResponse(
                        request_id=request.request_id,
                        success=True,
                        message="训练任务启动成功",
                        data={"task_id": request.request_id},
                    )
                # 启动失败，从活跃请求中移除
                self._active_requests.pop(request.request_id, None)
                return TrainingResponse(
                    request_id=request.request_id,
                    success=False,
                    message="训练任务启动失败",
                    error_code="TASK_START_FAILED",
                )
            return TrainingResponse(
                request_id=request.request_id,
                success=False,
                message="训练协调器未初始化",
                error_code="COORDINATOR_NOT_INITIALIZED",
            )

        except Exception as e:
            self.logger.error(f"启动训练任务异常 {request.request_id}: {e}")
            return TrainingResponse(
                request_id=request.request_id,
                success=False,
                message=f"启动训练任务异常: {e!s}",
                error_code="INTERNAL_ERROR",
            )

    def _validate_training_request(self, request: TrainingRequest) -> dict[str, Any]:
        """验证训练请求

        Args:
            request: 训练请求

        Returns:
            验证结果

        """
        # 检查必需字段
        if not request.model_config:
            return {"valid": False, "message": "缺少模型配置"}

        if not request.training_config:
            return {"valid": False, "message": "缺少训练配置"}

        # 检查请求ID唯一
        if request.request_id in self._active_requests:
            return {"valid": False, "message": "请求ID已存在"}

        # 检查模型配置
        required_model_fields = ["model_type", "model_params"]
        for field in required_model_fields:
            if field not in request.model_config:
                return {"valid": False, "message": f"模型配置缺少字段: {field}"}

        # 检查训练配置
        required_training_fields = ["epochs", "batch_size"]
        for field in required_training_fields:
            if field not in request.training_config:
                return {"valid": False, "message": f"训练配置缺少字段: {field}"}

        return {"valid": True, "message": "验证通过"}

    def stop_training(self, request_id: str) -> TrainingResponse:
        """停止训练任务

        Args:
            request_id: 请求ID

        Returns:
            训练响应

        """
        self.logger.info(f"停止训练任务: {request_id}")

        try:
            if request_id not in self._active_requests:
                return TrainingResponse(
                    request_id=request_id,
                    success=False,
                    message="训练任务不存在或已完成",
                    error_code="TASK_NOT_FOUND",
                )

            # 停止训练任务
            if self._training_coordinator:
                stop_result = self._training_coordinator.cancel_task(request_id)

                if stop_result:
                    # 从活跃请求中移除
                    # 修复：移除未使用的request变量
                    # request = self._active_requests.pop(request_id, None)
                    self._active_requests.pop(request_id, None)

                    # 添加到完成请求
                    response = TrainingResponse(
                        request_id=request_id,
                        success=True,
                        message="训练任务已停止",
                    )
                    self._completed_requests[request_id] = response

                    # 更新服务状态
                    if not self._active_requests:
                        self._service_status = TrainingServiceStatus.IDLE

                    return response
                return TrainingResponse(
                    request_id=request_id,
                    success=False,
                    message="停止训练任务失败",
                    error_code="TASK_STOP_FAILED",
                )
            return TrainingResponse(
                request_id=request_id,
                success=False,
                message="训练协调器未初始化",
                error_code="COORDINATOR_NOT_INITIALIZED",
            )

        except Exception as e:
            self.logger.error(f"停止训练任务异常 {request_id}: {e}")
            return TrainingResponse(
                request_id=request_id,
                success=False,
                message=f"停止训练任务异常: {e!s}",
                error_code="INTERNAL_ERROR",
            )

    def get_training_status(self, request_id: str) -> TrainingResponse:
        """获取训练状态

        Args:
            request_id: 请求ID

        Returns:
            训练响应

        """
        try:
            # 检查活跃请求
            if request_id in self._active_requests:
                if self._training_coordinator:
                    task_status = self._training_coordinator.get_task_status(request_id)
                    return TrainingResponse(
                        request_id=request_id,
                        success=True,
                        message="获取训练状态成功",
                        data={"status": task_status},
                    )
                return TrainingResponse(
                    request_id=request_id,
                    success=False,
                    message="训练协调器未初始化",
                    error_code="COORDINATOR_NOT_INITIALIZED",
                )

            # 检查完成请求
            if request_id in self._completed_requests:
                completed_response = self._completed_requests[request_id]
                return TrainingResponse(
                    request_id=request_id,
                    success=True,
                    message="训练任务已完成",
                    data={"status": "completed", "result": completed_response.to_dict()},
                )

            return TrainingResponse(
                request_id=request_id,
                success=False,
                message="训练任务不存在",
                error_code="TASK_NOT_FOUND",
            )

        except Exception as e:
            self.logger.error(f"获取训练状态异常 {request_id}: {e}")
            return TrainingResponse(
                request_id=request_id,
                success=False,
                message=f"获取训练状态异常: {e!s}",
                error_code="INTERNAL_ERROR",
            )

    def evaluate_model(
        self,
        model_id: str,
        test_data: Any,
        test_labels: Any,
        evaluation_config: dict[str, Any] | None = None,
    ) -> TrainingResponse:
        """评估模型

        Args:
            model_id: 模型ID
            test_data: 测试数据
            test_labels: 测试标签
            evaluation_config: 评估配置

        Returns:
            训练响应

        """
        self.logger.info(f"评估模型: {model_id}")

        try:
            if not self._training_evaluator:
                return TrainingResponse(
                    request_id=model_id,
                    success=False,
                    message="训练评估器未初始化",
                    error_code="EVALUATOR_NOT_INITIALIZED",
                )

            # 获取模型实例（这里需要从模型选择器或其他地方获取）
            if self._model_selector:
                model_info = self._model_selector.get_model_info(model_id)
                if not model_info:
                    return TrainingResponse(
                        request_id=model_id,
                        success=False,
                        message="模型不存在",
                        error_code="MODEL_NOT_FOUND",
                    )

                # Use the real model instance. Do NOT fabricate metrics.
                model_instance = self._model_selector.get_model_instance(model_id)
                if model_instance is None:
                    return TrainingResponse(
                        request_id=model_id,
                        success=False,
                        message="模型实例未注入，无法评估（已禁止返回模拟指标）",
                        error_code="NO_MODEL_INSTANCE",
                    )

                # Execute real evaluation via TrainingEvaluator.
                metrics = None
                if isinstance(evaluation_config, dict):
                    metrics = evaluation_config.get("metrics")

                evaluation = self._training_evaluator.evaluate_model(
                    model=model_instance,
                    test_data=test_data,
                    test_labels=test_labels,
                    model_id=model_id,
                    metrics=metrics,
                    metadata={
                        "evaluation_config": evaluation_config or {},
                        "source": "training_service.evaluate_model",
                    },
                )

                return TrainingResponse(
                    request_id=model_id,
                    success=True,
                    message="模型评估完成",
                    data={"evaluation_result": evaluation.to_dict()},
                )
            return TrainingResponse(
                request_id=model_id,
                success=False,
                message="模型选择器未初始化",
                error_code="SELECTOR_NOT_INITIALIZED",
            )

        except Exception as e:
            self.logger.error(f"评估模型异常 {model_id}: {e}")
            return TrainingResponse(
                request_id=model_id,
                success=False,
                message=f"评估模型异常: {e!s}",
                error_code="INTERNAL_ERROR",
            )

    def select_best_model(
        self,
        criteria: dict[str, Any] | None = None,
        strategy: str | None = None,
    ) -> TrainingResponse:
        """选择最佳模型

        Args:
            criteria: 选择标准
            strategy: 选择策略

        Returns:
            训练响应

        """
        self.logger.info("选择最佳模型")

        try:
            if not self._model_selector:
                return TrainingResponse(
                    request_id="model_selection",
                    success=False,
                    message="模型选择器未初始化",
                    error_code="SELECTOR_NOT_INITIALIZED",
                )

            selected_model = self._model_selector.select_model(
                criteria=criteria,
                strategy_name=strategy,
            )

            if selected_model:
                return TrainingResponse(
                    request_id="model_selection",
                    success=True,
                    message="模型选择成功",
                    data={"selected_model": selected_model.to_dict()},
                )
            return TrainingResponse(
                request_id="model_selection",
                success=False,
                message="没有找到合适的模型",
                error_code="NO_SUITABLE_MODEL",
            )

        except Exception as e:
            self.logger.error(f"选择最佳模型异常: {e}")
            return TrainingResponse(
                request_id="model_selection",
                success=False,
                message=f"选择最佳模型异常: {e!s}",
                error_code="INTERNAL_ERROR",
            )

    def get_service_status(self) -> dict[str, Any]:
        """获取服务状态

        Returns:
            服务状态信息

        """
        return {
            "service_status": self._service_status.value,
            "active_trainings": len(self._active_requests),
            "completed_trainings": len(self._completed_requests),
            "max_concurrent_trainings": self._max_concurrent_trainings,
            "components_status": {
                "training_coordinator": self._training_coordinator is not None,
                "training_evaluator": self._training_evaluator is not None,
                "reward_mechanism": self._reward_mechanism is not None,
                "model_selector": self._model_selector is not None,
            },
        }

    def cleanup_completed_requests(self, max_age_hours: int = 24) -> int:
        """清理完成的请求

        Args:
            max_age_hours: 最大保留时间（小时）

        Returns:
            清理的请求数量

        """
        from datetime import timedelta

        cutoff_time = datetime.now() - timedelta(hours=max_age_hours)

        requests_to_remove = []
        for request_id, response in self._completed_requests.items():
            if response.timestamp < cutoff_time:
                requests_to_remove.append(request_id)

        for request_id in requests_to_remove:
            del self._completed_requests[request_id]

        if requests_to_remove:
            self.logger.info(f"清理完成的请求: {len(requests_to_remove)} 个")

        return len(requests_to_remove)
