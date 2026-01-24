"""模型选择器 - 模型选择和管理

负责训练过程中的模型选择，包括：
- 模型候选池管理
- 模型性能比较和选择
- 模型版本管理
- 模型部署决策
"""

import logging
from datetime import datetime, timedelta
from enum import Enum
from typing import Any, Protocol

import numpy as np

from share.di import get_global_registry
from share.interfaces import IAuditService
from zcore.evaluation import compute_trading_fitness
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager

audit_service = get_global_registry().get_service(IAuditService)


class ModelStatus(Enum):
    """模型状态枚举"""

    CANDIDATE = "candidate"  # 候选模型
    TRAINING = "training"  # 训练中
    VALIDATING = "validating"  # 验证中
    ACTIVE = "active"  # 活跃模型
    DEPRECATED = "deprecated"  # 已弃用
    FAILED = "failed"  # 失败


class SelectionCriteria(Enum):
    """选择标准枚举"""

    PERFORMANCE = "performance"  # 性能优先
    STABILITY = "stability"  # 稳定性优先
    RISK_ADJUSTED = "risk_adjusted"  # 风险调整优先
    ENSEMBLE = "ensemble"  # 集成优先
    LATEST = "latest"  # 最新优先
    CUSTOM = "custom"  # 自定义标准


class ModelInfo:
    """模型信息类"""

    def __init__(
        self,
        model_id: str,
        model_instance: Any,
        metadata: dict[str, Any] | None = None,
        performance_metrics: dict[str, float] | None = None,
        status: ModelStatus = ModelStatus.CANDIDATE,
        created_at: datetime | None = None,
    ):
        self.model_id = model_id
        self.model_instance = model_instance
        self.metadata = metadata or {}
        self.performance_metrics = performance_metrics or {}
        self.status = status
        self.created_at = created_at or datetime.now()
        self.last_updated = datetime.now()
        self.selection_count = 0
        self.trace_id = audit_service.generate_trace_id()

    def update_metrics(self, metrics: dict[str, float]) -> None:
        """更新性能指标"""
        self.performance_metrics.update(metrics)
        self.last_updated = datetime.now()

    def update_status(self, status: ModelStatus) -> None:
        """更新模型状态"""
        self.status = status
        self.last_updated = datetime.now()

    def increment_selection(self) -> None:
        """增加选择计数"""
        self.selection_count += 1
        self.last_updated = datetime.now()

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            "model_id": self.model_id,
            "metadata": self.metadata,
            "performance_metrics": self.performance_metrics,
            "status": self.status.value,
            "created_at": self.created_at.isoformat(),
            "last_updated": self.last_updated.isoformat(),
            "selection_count": self.selection_count,
            "trace_id": self.trace_id,
        }


class ModelProtocol(Protocol):
    """模型协议"""

    def predict(self, X: Any) -> Any:
        """模型预测"""
        ...

    def fit(self, X: Any, y: Any) -> None:
        """模型训练"""
        ...

    def get_params(self) -> dict[str, Any]:
        """获取模型参数"""
        ...

    def set_params(self, **params) -> None:
        """设置模型参数"""
        ...


class SelectionStrategy(Protocol):
    """选择策略协议"""

    def select(
        self,
        candidates: list[ModelInfo],
        criteria: dict[str, Any],
    ) -> ModelInfo | None:
        """选择模型"""
        ...

    def get_strategy_info(self) -> dict[str, Any]:
        """获取策略信息"""
        ...


class PerformanceBasedStrategy:
    """基于性能的选择策略"""

    def __init__(self, primary_metric: str = "accuracy", weights: dict[str, float] | None = None):
        self.primary_metric = primary_metric
        self.weights = weights or {primary_metric: 1.0}

    def select(
        self,
        candidates: list[ModelInfo],
        criteria: dict[str, Any],
    ) -> ModelInfo | None:
        """基于性能选择模型"""
        if not candidates:
            return None

        # 过滤有效候选者
        valid_candidates = [
            model
            for model in candidates
            if model.status in [ModelStatus.CANDIDATE, ModelStatus.ACTIVE]
            and self.primary_metric in model.performance_metrics
        ]

        if not valid_candidates:
            return None

        # 计算综合得分
        best_model = None
        best_score = float("-inf")

        for model in valid_candidates:
            score = 0.0
            total_weight = 0.0

            for metric, weight in self.weights.items():
                if metric in model.performance_metrics:
                    score += model.performance_metrics[metric] * weight
                    total_weight += weight

            if total_weight > 0:
                normalized_score = score / total_weight
                if normalized_score > best_score:
                    best_score = normalized_score
                    best_model = model

        return best_model

    def get_strategy_info(self) -> dict[str, Any]:
        """获取策略信息"""
        return {
            "strategy_type": "performance_based",
            "primary_metric": self.primary_metric,
            "weights": self.weights,
        }


class StabilityBasedStrategy:
    """基于稳定性的选择策略"""

    def __init__(self, stability_window: int = 10, variance_threshold: float = 0.1):
        self.stability_window = stability_window
        self.variance_threshold = variance_threshold

    def select(
        self,
        candidates: list[ModelInfo],
        criteria: dict[str, Any],
    ) -> ModelInfo | None:
        """基于稳定性选择模型"""
        if not candidates:
            return None

        # 获取历史性能数据（这里简化处理）
        stable_candidates = []

        for model in candidates:
            if model.status in [ModelStatus.CANDIDATE, ModelStatus.ACTIVE]:
                # 检查性能指标的稳定性
                if "performance_history" in model.metadata:
                    history = model.metadata["performance_history"]
                    if len(history) >= self.stability_window:
                        recent_performance = history[-self.stability_window :]
                        variance = np.var(recent_performance)
                        if variance <= self.variance_threshold:
                            stable_candidates.append((model, variance))

        if not stable_candidates:
            # 如果没有稳定的候选者，选择方差最小的
            for model in candidates:
                if model.status in [ModelStatus.CANDIDATE, ModelStatus.ACTIVE]:
                    stable_candidates.append((model, float("inf")))

        if stable_candidates:
            # 选择方差最小的模型
            return min(stable_candidates, key=lambda x: x[1])[0]

        return None

    def get_strategy_info(self) -> dict[str, Any]:
        """获取策略信息"""
        return {
            "strategy_type": "stability_based",
            "stability_window": self.stability_window,
            "variance_threshold": self.variance_threshold,
        }


class ModelSelector(UnifiedBaseManager):
    """模型选择器

    提供统一的模型选择和管理功能，包括：
    - 模型候选池管理
    - 多种选择策略
    - 模型性能跟踪
    - 模型版本管理
    """

    def __init__(
        self,
        config: dict[str, Any] | None = None,
        config_manager=None,
        logger: logging.Logger | None = None,
        **kwargs,
    ):
        """初始化模型选择器

        Args:
            config: 配置字典
            config_manager: 配置管理器
            logger: 日志记录器
            **kwargs: 其他初始化参数

        """
        super().__init__(
            manager_name="model_selector",
            config=config,
            config_manager=config_manager,
            logger=logger,
            **kwargs,
        )

        # 模型管理
        self._model_pool: dict[str, ModelInfo] = {}
        self._active_models: dict[str, ModelInfo] = {}
        self._selection_strategies: dict[str, SelectionStrategy] = {}

        # 选择配置
        self._default_strategy = self._config.get("default_strategy", "performance_based")
        self._max_active_models = self._config.get("max_active_models", 3)
        self._model_retention_days = self._config.get("model_retention_days", 30)
        self._auto_cleanup = self._config.get("auto_cleanup", True)

        # 选择历史
        self._selection_history: list[dict[str, Any]] = []

        # 统计信息
        self._selection_stats = {
            "total_selections": 0,
            "successful_selections": 0,
            "failed_selections": 0,
            "average_model_lifetime": 0.0,
        }

    def _initialize(self, **kwargs) -> None:
        """初始化模型选择器"""
        # 注册默认选择策略
        self._register_default_strategies()
        self._logger.info("模型选择器初始化完成")

    def _register_default_strategies(self) -> None:
        """注册默认选择策略"""
        # 性能优先策略
        performance_strategy = PerformanceBasedStrategy(
            primary_metric=self._config.get("primary_metric", "accuracy"),
            weights=self._config.get("metric_weights", {"accuracy": 1.0}),
        )
        self.register_selection_strategy("performance_based", performance_strategy)

        # 稳定性优先策略
        stability_strategy = StabilityBasedStrategy(
            stability_window=self._config.get("stability_window", 10),
            variance_threshold=self._config.get("variance_threshold", 0.1),
        )
        self.register_selection_strategy("stability_based", stability_strategy)

    def register_model(
        self,
        model_id: str,
        model_instance: ModelProtocol,
        metadata: dict[str, Any] | None = None,
        performance_metrics: dict[str, float] | None = None,
        status: ModelStatus = ModelStatus.CANDIDATE,
    ) -> bool:
        """注册模型到候选池

        Args:
            model_id: 模型ID
            model_instance: 模型实例
            metadata: 元数据
            performance_metrics: 性能指标
            status: 模型状态

        Returns:
            是否注册成功

        """
        if model_id in self._model_pool:
            self._logger.warning(f"模型 {model_id} 已存在，将更新")

        model_info = ModelInfo(
            model_id=model_id,
            model_instance=model_instance,
            metadata=metadata,
            performance_metrics=performance_metrics,
            status=status,
        )

        # B-line diagnostics (monitoring-only): unified fitness score snapshot for governance/UI.
        # This does not change selection logic.
        if "fitness_diagnostics" not in model_info.metadata:
            fitness = compute_trading_fitness(model_info.performance_metrics)
            model_info.metadata["fitness_diagnostics"] = {
                "status": str(fitness.status),
                "score": float(fitness.score),
                "policy_version_id": str(fitness.policy_version_id),
                "missing_fields": list((fitness.breakdown or {}).get("missing_fields", [])),
            }

        self._model_pool[model_id] = model_info
        self._logger.info(f"注册模型: {model_id}, 状态: {status.value}")

        # 如果是活跃模型，同时添加到活跃模型池
        if status == ModelStatus.ACTIVE:
            self._active_models[model_id] = model_info

        return True

    def register_selection_strategy(
        self,
        strategy_name: str,
        strategy: SelectionStrategy,
    ) -> None:
        """注册选择策略

        Args:
            strategy_name: 策略名称
            strategy: 策略实例

        """
        self._selection_strategies[strategy_name] = strategy
        self._logger.info(f"注册选择策略: {strategy_name}")

    def select_model(
        self,
        criteria: dict[str, Any] | None = None,
        strategy_name: str | None = None,
        candidate_filter: dict[str, Any] | None = None,
    ) -> ModelInfo | None:
        """选择最佳模型

        Args:
            criteria: 选择标准
            strategy_name: 策略名称
            candidate_filter: 候选者过滤条件

        Returns:
            选中的模型信息

        """
        strategy_name = strategy_name or self._default_strategy
        criteria = criteria or {}

        if strategy_name not in self._selection_strategies:
            self._logger.error(f"未找到选择策略: {strategy_name}")
            return None

        # 获取候选模型
        candidates = self._get_candidates(candidate_filter)
        if not candidates:
            self._logger.warning("没有可用的候选模型")
            return None

        # 执行选择
        try:
            strategy = self._selection_strategies[strategy_name]
            selected_model = strategy.select(candidates, criteria)

            if selected_model:
                # 更新选择统计
                selected_model.increment_selection()
                self._selection_stats["total_selections"] += 1
                self._selection_stats["successful_selections"] += 1

                # 记录选择历史
                selection_record = {
                    "timestamp": datetime.now().isoformat(),
                    "strategy": strategy_name,
                    "criteria": criteria,
                    "selected_model_id": selected_model.model_id,
                    "candidate_count": len(candidates),
                    "trace_id": audit_service.generate_trace_id(),
                }
                self._selection_history.append(selection_record)

                self._logger.info(f"选择模型成功: {selected_model.model_id}, 策略: {strategy_name}")
                return selected_model
            self._selection_stats["failed_selections"] += 1
            self._logger.warning(f"模型选择失败，策略: {strategy_name}")
            return None

        except Exception as e:
            self._selection_stats["failed_selections"] += 1
            self._logger.error(f"模型选择异常: {e}")
            return None

    def _get_candidates(self, filter_criteria: dict[str, Any] | None = None) -> list[ModelInfo]:
        """获取候选模型列表

        Args:
            filter_criteria: 过滤条件

        Returns:
            候选模型列表

        """
        candidates = list(self._model_pool.values())

        if filter_criteria:
            # 按状态过滤
            if "status" in filter_criteria:
                allowed_statuses = filter_criteria["status"]
                if not isinstance(allowed_statuses, list):
                    allowed_statuses = [allowed_statuses]
                candidates = [m for m in candidates if m.status in allowed_statuses]

            # 按性能指标过滤
            if "min_performance" in filter_criteria:
                min_perf = filter_criteria["min_performance"]
                for metric, min_value in min_perf.items():
                    candidates = [
                        m
                        for m in candidates
                        if (
                            metric in m.performance_metrics
                            and m.performance_metrics[metric] >= min_value
                        )
                    ]

            # 按创建时间过滤
            if "max_age_days" in filter_criteria:
                max_age = timedelta(days=filter_criteria["max_age_days"])
                cutoff_time = datetime.now() - max_age
                candidates = [m for m in candidates if m.created_at >= cutoff_time]

        return candidates

    def activate_model(self, model_id: str) -> bool:
        """激活模型

        Args:
            model_id: 模型ID

        Returns:
            是否激活成功

        """
        if model_id not in self._model_pool:
            self._logger.error(f"模型不存在: {model_id}")
            return False

        model_info = self._model_pool[model_id]

        # 检查活跃模型数量限制
        if len(self._active_models) >= self._max_active_models:
            # 需要先停用一些模型
            self._deactivate_oldest_model()

        # 激活模型
        model_info.update_status(ModelStatus.ACTIVE)
        self._active_models[model_id] = model_info

        self._logger.info(f"激活模型: {model_id}")
        return True

    def deactivate_model(self, model_id: str) -> bool:
        """停用模型

        Args:
            model_id: 模型ID

        Returns:
            是否停用成功

        """
        if model_id not in self._active_models:
            self._logger.warning(f"模型未激活: {model_id}")
            return False

        model_info = self._active_models[model_id]
        model_info.update_status(ModelStatus.CANDIDATE)
        del self._active_models[model_id]

        self._logger.info(f"停用模型: {model_id}")
        return True

    def _deactivate_oldest_model(self) -> None:
        """停用最旧的活跃模型"""
        if not self._active_models:
            return

        oldest_model = min(
            self._active_models.values(),
            key=lambda m: m.last_updated,
        )
        self.deactivate_model(oldest_model.model_id)

    def update_model_performance(
        self,
        model_id: str,
        performance_metrics: dict[str, float],
    ) -> bool:
        """更新模型性能指标

        Args:
            model_id: 模型ID
            performance_metrics: 性能指标

        Returns:
            是否更新成功

        """
        if model_id not in self._model_pool:
            self._logger.error(f"模型不存在: {model_id}")
            return False

        model_info = self._model_pool[model_id]
        model_info.update_metrics(performance_metrics)

        # 更新性能历史
        if "performance_history" not in model_info.metadata:
            model_info.metadata["performance_history"] = []

        # 添加到历史记录（这里简化为只记录主要指标）
        primary_metric = self._config.get("primary_metric", "accuracy")
        if primary_metric in performance_metrics:
            model_info.metadata["performance_history"].append(
                performance_metrics[primary_metric],
            )

            # 限制历史记录长度
            max_history = self._config.get("max_performance_history", 100)
            if len(model_info.metadata["performance_history"]) > max_history:
                model_info.metadata["performance_history"] = model_info.metadata[
                    "performance_history"
                ][-max_history:]

        self._logger.info(f"更新模型性能: {model_id}")
        return True

    def get_model_info(self, model_id: str) -> dict[str, Any] | None:
        """获取模型信息

        Args:
            model_id: 模型ID

        Returns:
            模型信息字典

        """
        if model_id in self._model_pool:
            return self._model_pool[model_id].to_dict()
        return None

    def get_model_instance(self, model_id: str) -> Any | None:
        """Return the underlying model instance for evaluation/training.

        Note:
        - `get_model_info()` returns a JSON-serializable dict and intentionally
          excludes the raw model object.
        - This helper keeps the evidence chain honest: callers can evaluate a
          real model instance instead of fabricating metrics.
        """
        if model_id in self._model_pool:
            return self._model_pool[model_id].model_instance
        return None

    def get_active_models(self) -> list[dict[str, Any]]:
        """获取活跃模型列表

        Returns:
            活跃模型信息列表

        """
        return [model.to_dict() for model in self._active_models.values()]

    def get_model_rankings(
        self,
        metric: str = "accuracy",
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        """获取模型排名

        Args:
            metric: 排名指标
            limit: 限制返回数量

        Returns:
            排名列表

        """
        # 过滤有该指标的模型
        models_with_metric = [
            model for model in self._model_pool.values() if metric in model.performance_metrics
        ]

        # 按指标排序
        sorted_models = sorted(
            models_with_metric,
            key=lambda m: m.performance_metrics[metric],
            reverse=True,
        )

        if limit:
            sorted_models = sorted_models[:limit]

        return [
            {
                "rank": i + 1,
                "model_id": model.model_id,
                "metric_value": model.performance_metrics[metric],
                "status": model.status.value,
                "selection_count": model.selection_count,
            }
            for i, model in enumerate(sorted_models)
        ]

    def cleanup_old_models(self, force: bool = False) -> int:
        """清理旧模型

        Args:
            force: 是否强制清理

        Returns:
            清理的模型数量

        """
        if not self._auto_cleanup and not force:
            return 0

        cutoff_time = datetime.now() - timedelta(days=self._model_retention_days)

        models_to_remove = []
        for model_id, model_info in self._model_pool.items():
            if (
                model_info.status in [ModelStatus.DEPRECATED, ModelStatus.FAILED]
                and model_info.last_updated < cutoff_time
            ):
                models_to_remove.append(model_id)

        # 移除旧模型
        for model_id in models_to_remove:
            del self._model_pool[model_id]
            if model_id in self._active_models:
                del self._active_models[model_id]

        if models_to_remove:
            self._logger.info(f"清理旧模型: {len(models_to_remove)} 个")

        return len(models_to_remove)

    def get_selection_history(self, limit: int | None = None) -> list[dict[str, Any]]:
        """获取选择历史

        Args:
            limit: 限制返回数量

        Returns:
            选择历史列表

        """
        history = self._selection_history
        if limit:
            history = history[-limit:]
        return history

    def get_selection_statistics(self) -> dict[str, Any]:
        """获取选择统计信息

        Returns:
            统计信息字典

        """
        stats = self._selection_stats.copy()

        # 添加当前状态信息
        stats.update(
            {
                "total_models": len(self._model_pool),
                "active_models": len(self._active_models),
                "candidate_models": len(
                    [m for m in self._model_pool.values() if m.status == ModelStatus.CANDIDATE]
                ),
                "deprecated_models": len(
                    [m for m in self._model_pool.values() if m.status == ModelStatus.DEPRECATED]
                ),
                "registered_strategies": list(self._selection_strategies.keys()),
                "default_strategy": self._default_strategy,
            }
        )

        # 计算平均模型生命周期
        if self._model_pool:
            lifetimes = []
            for model in self._model_pool.values():
                lifetime = (
                    model.last_updated - model.created_at
                ).total_seconds() / 86400  # 转换为天
                lifetimes.append(lifetime)
            stats["average_model_lifetime"] = np.mean(lifetimes)

        return stats
