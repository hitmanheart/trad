#!/usr/bin/env python3
"""训练评估器

提供模型训练结果的评估功能

注意：EvaluationMetric 已迁移到 share.types.performance_types
"""

import logging
from collections.abc import Mapping
from datetime import datetime
from typing import Protocol, SupportsFloat, SupportsIndex, SupportsInt, cast
from uuid import uuid4

import numpy as np

logger = logging.getLogger(__name__)
TRAINING_EVALUATOR_METRIC_EXCEPTIONS = (
    TypeError,
    ValueError,
    FloatingPointError,
    AttributeError,
    OverflowError,
)
TRAINING_EVALUATOR_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
    OverflowError,
)

JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _string_list(value: object, default: list[str]) -> list[str]:
    if not isinstance(value, list):
        return list(default)
    return [item for item in value if isinstance(item, str)]


def _float_config(config: Mapping[str, object], key: str, default: float) -> float:
    value = config.get(key, default)
    return float(cast(str | bytes | bytearray | SupportsFloat | SupportsIndex, value))


def _int_config(config: Mapping[str, object], key: str, default: int) -> int:
    value = config.get(key, default)
    return int(cast(str | bytes | bytearray | SupportsInt, value))


def _bool_config(config: Mapping[str, object], key: str, default: bool) -> bool:
    return bool(config.get(key, default))


def _object_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _generate_trace_id() -> str:
    # Local trace id generator to avoid hard dependency on share.di (being retired).
    return uuid4().hex

# 向后兼容导入
from share.types.performance_types import EvaluationMetric
from zcore.evaluation import compute_trading_fitness
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager

# NOTE: share.di is being retired. This module must remain usable without global registry lookups.


# 注意：EvaluationMetric 已迁移到 share.types.performance_types
# 此处保留注释以说明迁移情况


class ModelProtocol(Protocol):
    """模型协议"""

    def predict(self, X: object) -> object:
        """模型预测"""
        ...

    def get_model_info(self) -> JsonDict:
        """获取模型信息"""
        ...


class EvaluationResult:
    """评估结果类"""

    def __init__(
        self,
        model_id: str,
        metrics: dict[str, float | None],
        metadata: Mapping[str, object] | None = None,
        timestamp: datetime | None = None,
    ) -> None:
        self.model_id = model_id
        self.metrics = metrics
        self.metadata: JsonDict = dict(metadata or {})
        self.timestamp = timestamp or datetime.now()
        self.trace_id = _generate_trace_id()

    def get_score(self, metric: str | EvaluationMetric) -> float | None:
        """获取指定指标的分数"""
        metric_name = metric.value if isinstance(metric, EvaluationMetric) else metric
        return self.metrics.get(metric_name)

    def to_dict(self) -> JsonDict:
        """转换为字典格式"""
        return {
            "model_id": self.model_id,
            "metrics": self.metrics,
            "metadata": self.metadata,
            "timestamp": self.timestamp.isoformat(),
            "trace_id": self.trace_id,
        }


class TrainingEvaluator(UnifiedBaseManager):
    """训练评估器

    提供统一的模型评估功能，包括：
    - 性能指标计算
    - 模型比较分析
    - 评估报告生成
    - 质量评分
    """

    def __init__(
        self,
        config: Mapping[str, object] | None = None,
        config_manager: object | None = None,
        logger: logging.Logger | None = None,
        logger_name: str | None = None,
        auto_initialize: bool = True,
        **kwargs: object,
    ) -> None:
        """初始化训练评估器

        Args:
            config: 配置字典
            config_manager: 配置管理器
            logger: 日志记录器
            **kwargs: 其他初始化参数

        """
        super().__init__(
            manager_name="training_evaluator",
            config=config,
            config_manager=config_manager,
            logger=logger,
            logger_name=logger_name,
            auto_initialize=False,
        )

        # 评估配置
        default_metric_values = [
            EvaluationMetric.ACCURACY.value,
            EvaluationMetric.SHARPE_RATIO.value,
            EvaluationMetric.MAX_DRAWDOWN.value,
        ]
        self._default_metrics: list[str] = _string_list(
            self._config.get("default_metrics", default_metric_values),
            default_metric_values,
        )
        self._evaluation_threshold: float = _float_config(
            self._config,
            "evaluation_threshold",
            0.6,
        )
        self._enable_cross_validation: bool = _bool_config(
            self._config,
            "enable_cross_validation",
            True,
        )
        self._cv_folds: int = _int_config(self._config, "cv_folds", 5)

        # 评估历史
        self._evaluation_history: list[EvaluationResult] = []
        self._model_rankings: dict[str, float] = {}

        if auto_initialize:
            self.initialize(**kwargs)

    def _initialize(self, **kwargs) -> None:
        """初始化训练评估器"""
        self._logger.info("训练评估器初始化完成")

    def evaluate_model(
        self,
        model: ModelProtocol,
        test_data: object,
        test_labels: object,
        model_id: str | None = None,
        metrics: list[str | EvaluationMetric] | None = None,
        metadata: Mapping[str, object] | None = None,
    ) -> EvaluationResult:
        """评估单个模型

        Args:
            model: 待评估的模型
            test_data: 测试数据
            test_labels: 测试标签
            model_id: 模型ID
            metrics: 评估指标列表
            metadata: 额外元数据

        Returns:
            评估结果

        """
        if model_id is None:
            model_id = f"model_{_generate_trace_id()}"

        metric_inputs: list[str | EvaluationMetric]
        if metrics is None:
            metric_inputs = list(self._default_metrics)
        else:
            metric_inputs = metrics

        # 标准化指标名称
        metric_names = []
        for metric in metric_inputs:
            if isinstance(metric, EvaluationMetric):
                metric_names.append(metric.value)
            else:
                metric_names.append(metric)

        self._logger.info("开始评估模型: %s, 指标: %s", model_id, metric_names)

        try:
            # 获取模型预测
            predictions = model.predict(test_data)

            # 计算各项指标
            calculated_metrics: dict[str, float | None] = {}
            for metric_name in metric_names:
                try:
                    score = self._calculate_metric(metric_name, test_labels, predictions)
                    calculated_metrics[metric_name] = score
                except TRAINING_EVALUATOR_METRIC_EXCEPTIONS as e:
                    self._logger.warning("计算指标 %s 失败: %s", metric_name, e)
                    calculated_metrics[metric_name] = None

            # 创建评估结果
            evaluation_result = EvaluationResult(
                model_id=model_id,
                metrics=calculated_metrics,
                metadata={
                    **dict(metadata or {}),
                    "model_info": model.get_model_info(),
                    "test_data_shape": getattr(test_data, "shape", None),
                    "evaluator_config": {
                        "cv_enabled": self._enable_cross_validation,
                        "cv_folds": self._cv_folds,
                    },
                },
            )

            # 保存评估历史
            self._evaluation_history.append(evaluation_result)

            # 更新模型排名
            overall_score = self._calculate_overall_score(calculated_metrics)
            self._model_rankings[model_id] = overall_score
            # Diagnostics-only (B-line): unified fitness scoring from evidence-like metrics.
            # This does not change ranking/selection logic.
            fitness = compute_trading_fitness(
                {
                    "total_return": calculated_metrics.get(EvaluationMetric.TOTAL_RETURN.value),
                    "sharpe_ratio": calculated_metrics.get(EvaluationMetric.SHARPE_RATIO.value),
                    "max_drawdown": calculated_metrics.get(EvaluationMetric.MAX_DRAWDOWN.value),
                    "win_rate": calculated_metrics.get(EvaluationMetric.WIN_RATE.value),
                }
            )
            evaluation_result.metadata["overall_score"] = float(overall_score)
            evaluation_result.metadata["fitness_diagnostics"] = {
                "status": str(fitness.status),
                "score": float(fitness.score),
                "policy_version_id": str(fitness.policy_version_id),
                "missing_fields": _object_list(
                    (fitness.breakdown or {}).get("missing_fields", []),
                ),
            }

            self._logger.info("模型评估完成: %s, 综合得分: %.4f", model_id, overall_score)
            return evaluation_result

        except TRAINING_EVALUATOR_RECOVERABLE_EXCEPTIONS as e:
            self._logger.error("模型评估失败 %s: %s", model_id, e)
            raise

    def _calculate_metric(self, metric_name: str, y_true: object, y_pred: object) -> float:
        """计算单个评估指标

        Args:
            metric_name: 指标名称
            y_true: 真实标签
            y_pred: 预测结果

        Returns:
            指标值

        """
        # 转换为numpy数组
        if hasattr(y_true, "values"):
            y_true = y_true.values
        if hasattr(y_pred, "values"):
            y_pred = y_pred.values

        y_true = np.asarray(y_true)
        y_pred = np.asarray(y_pred)

        if metric_name == EvaluationMetric.ACCURACY.value:
            return self._calculate_accuracy(y_true, y_pred)
        if metric_name == EvaluationMetric.PRECISION.value:
            return self._calculate_precision(y_true, y_pred)
        if metric_name == EvaluationMetric.RECALL.value:
            return self._calculate_recall(y_true, y_pred)
        if metric_name == EvaluationMetric.F1_SCORE.value:
            return self._calculate_f1_score(y_true, y_pred)
        if metric_name == EvaluationMetric.SHARPE_RATIO.value:
            return self._calculate_sharpe_ratio(y_pred)
        if metric_name == EvaluationMetric.MAX_DRAWDOWN.value:
            return self._calculate_max_drawdown(y_pred)
        if metric_name == EvaluationMetric.TOTAL_RETURN.value:
            return self._calculate_total_return(y_pred)
        if metric_name == EvaluationMetric.WIN_RATE.value:
            return self._calculate_win_rate(y_pred)
        raise ValueError(f"不支持的评估指标: {metric_name}")

    def _calculate_accuracy(self, y_true: np.ndarray, y_pred: np.ndarray) -> float:
        """计算准确率"""
        # 对于回归问题，使用阈值判断
        if len(np.unique(y_true)) > 10:  # 假设是回归问题
            threshold = np.std(y_true) * 0.1
            correct = np.abs(y_true - y_pred) <= threshold
            return float(np.mean(correct))
        # 分类问题
        return float(np.mean(y_true == np.round(y_pred)))

    def _calculate_precision(self, y_true: np.ndarray, y_pred: np.ndarray) -> float:
        """计算精确率"""
        y_pred_binary = np.round(y_pred).astype(int)
        y_true_binary = y_true.astype(int)

        tp = np.sum((y_pred_binary == 1) & (y_true_binary == 1))
        fp = np.sum((y_pred_binary == 1) & (y_true_binary == 0))

        return tp / (tp + fp) if (tp + fp) > 0 else 0.0

    def _calculate_recall(self, y_true: np.ndarray, y_pred: np.ndarray) -> float:
        """计算召回率"""
        y_pred_binary = np.round(y_pred).astype(int)
        y_true_binary = y_true.astype(int)

        tp = np.sum((y_pred_binary == 1) & (y_true_binary == 1))
        fn = np.sum((y_pred_binary == 0) & (y_true_binary == 1))

        return tp / (tp + fn) if (tp + fn) > 0 else 0.0

    def _calculate_f1_score(self, y_true: np.ndarray, y_pred: np.ndarray) -> float:
        """计算F1分数"""
        precision = self._calculate_precision(y_true, y_pred)
        recall = self._calculate_recall(y_true, y_pred)

        return 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0

    def _calculate_sharpe_ratio(self, returns: np.ndarray, risk_free_rate: float = 0.02) -> float:
        """计算夏普比率"""
        if len(returns) == 0:
            return 0.0

        excess_returns = returns - risk_free_rate / 252  # 假设日收益率
        return float(
            np.mean(excess_returns) / np.std(excess_returns) if np.std(excess_returns) > 0 else 0.0
        )

    def _calculate_max_drawdown(self, returns: np.ndarray) -> float:
        """计算最大回撤"""
        if len(returns) == 0:
            return 0.0

        cumulative = np.cumprod(1 + returns)
        running_max = np.maximum.accumulate(cumulative)
        drawdown = (cumulative - running_max) / running_max
        return float(np.min(drawdown))

    def _calculate_total_return(self, returns: np.ndarray) -> float:
        """计算总收益率"""
        if len(returns) == 0:
            return 0.0
        return float(np.prod(1 + returns) - 1)

    def _calculate_win_rate(self, returns: np.ndarray) -> float:
        """计算胜率"""
        if len(returns) == 0:
            return 0.0
        return float(np.mean(returns > 0))

    def _calculate_overall_score(self, metrics: dict[str, float | None]) -> float:
        """计算综合评分

        Args:
            metrics: 指标字典

        Returns:
            综合评分 (0-1)

        """
        # 定义指标权重
        weights = {
            EvaluationMetric.ACCURACY.value: 0.2,
            EvaluationMetric.SHARPE_RATIO.value: 0.3,
            EvaluationMetric.MAX_DRAWDOWN.value: 0.2,  # 负向指标，需要转换
            EvaluationMetric.TOTAL_RETURN.value: 0.2,
            EvaluationMetric.WIN_RATE.value: 0.1,
        }

        total_score = 0.0
        total_weight = 0.0

        for metric_name, value in metrics.items():
            if value is None:
                continue

            weight = weights.get(metric_name, 0.1)

            # 标准化指标值到0-1范围
            if metric_name == EvaluationMetric.MAX_DRAWDOWN.value:
                # 最大回撤是负向指标，转换为正向
                normalized_value = max(0, 1 + value)  # value通常是负数
            elif metric_name in [EvaluationMetric.SHARPE_RATIO.value]:
                # 夏普比率标准化
                normalized_value = min(1.0, max(0.0, (value + 2) / 4))  # 假设范围-2到2
            else:
                # 其他指标假设已经在0-1范围内
                normalized_value = min(1.0, max(0.0, value))

            total_score += weight * normalized_value
            total_weight += weight

        return total_score / total_weight if total_weight > 0 else 0.0

    def compare_models(self, model_ids: list[str]) -> JsonDict:
        """比较多个模型

        Args:
            model_ids: 模型ID列表

        Returns:
            比较结果

        """
        # 获取指定模型的评估结果
        model_results: dict[str, EvaluationResult] = {}
        for model_id in model_ids:
            results = [r for r in self._evaluation_history if r.model_id == model_id]
            if results:
                model_results[model_id] = results[-1]  # 使用最新的评估结果

        if not model_results:
            return {"error": "没有找到指定模型的评估结果"}

        # 生成比较报告
        metrics_comparison: dict[str, dict[str, float]] = {}
        rankings: dict[str, str] = {}
        comparison: JsonDict = {
            "models": list(model_results.keys()),
            "metrics_comparison": metrics_comparison,
            "rankings": rankings,
            "best_model": None,
            "summary": {},
        }

        # 按指标比较
        all_metrics: set[str] = set()
        for result in model_results.values():
            all_metrics.update(result.metrics.keys())

        for metric in all_metrics:
            metric_scores: dict[str, float] = {}
            for model_id, result in model_results.items():
                score = result.metrics.get(metric)
                if score is not None:
                    metric_scores[model_id] = score

            if metric_scores:
                metrics_comparison[metric] = metric_scores
                # 找出该指标的最佳模型
                if metric == EvaluationMetric.MAX_DRAWDOWN.value:
                    # 最大回撤越小越好
                    best_model = max(metric_scores.items(), key=lambda x: x[1])[0]
                else:
                    # 其他指标越大越好
                    best_model = max(metric_scores.items(), key=lambda x: x[1])[0]
                rankings[metric] = best_model

        # 综合排名
        overall_scores = {
            model_id: self._model_rankings.get(model_id, 0.0) for model_id in model_ids
        }
        comparison["best_model"] = max(overall_scores.items(), key=lambda x: x[1])[0]
        comparison["summary"] = {
            "total_models": len(model_results),
            "evaluated_metrics": len(all_metrics),
            "best_overall": comparison["best_model"],
            "overall_scores": overall_scores,
        }

        return comparison

    def get_evaluation_history(self, model_id: str | None = None) -> JsonRows:
        """获取评估历史

        Args:
            model_id: 模型ID，如果不提供则返回所有历史

        Returns:
            评估历史列表

        """
        if model_id is None:
            return [result.to_dict() for result in self._evaluation_history]
        return [
            result.to_dict() for result in self._evaluation_history if result.model_id == model_id
        ]

    def get_model_rankings(self) -> dict[str, float]:
        """获取模型排名

        Returns:
            模型排名字典 {model_id: score}

        """
        return dict(sorted(self._model_rankings.items(), key=lambda x: x[1], reverse=True))

    def clear_history(self, model_id: str | None = None) -> int:
        """清理评估历史

        Args:
            model_id: 模型ID，如果不提供则清理所有历史

        Returns:
            清理的记录数量

        """
        if model_id is None:
            count = len(self._evaluation_history)
            self._evaluation_history.clear()
            self._model_rankings.clear()
            self._logger.info("清理了所有评估历史: %s 条记录", count)
            return count
        original_count = len(self._evaluation_history)
        self._evaluation_history = [r for r in self._evaluation_history if r.model_id != model_id]
        self._model_rankings.pop(model_id, None)
        cleared_count = original_count - len(self._evaluation_history)
        self._logger.info("清理了模型 %s 的评估历史: %s 条记录", model_id, cleared_count)
        return cleared_count

    def _get_default_config(self) -> JsonDict:
        """获取默认配置

        Returns:
            默认配置字典

        """
        return {
            "default_metrics": [
                EvaluationMetric.ACCURACY.value,
                EvaluationMetric.SHARPE_RATIO.value,
                EvaluationMetric.MAX_DRAWDOWN.value,
            ],
            "evaluation_threshold": 0.6,
            "enable_cross_validation": True,
            "cv_folds": 5,
            "risk_free_rate": 0.02,
            "evaluation_episodes": 100,
            "batch_size": 32,
        }

    def _validate_config_impl(self) -> None:
        """配置验证的具体实现"""
        # 验证评估阈值
        threshold = _float_config(self._config, "evaluation_threshold", 0.6)
        if not 0 <= threshold <= 1:
            raise ValueError(f"evaluation_threshold 必须在 0-1 范围内，当前值: {threshold}")

        # 验证交叉验证折数
        cv_folds = _int_config(self._config, "cv_folds", 5)
        if not isinstance(cv_folds, int) or cv_folds < 2:
            raise ValueError(f"cv_folds 必须是大于等于2的整数，当前值: {cv_folds}")

        # 验证默认指标
        default_metrics = _string_list(self._config.get("default_metrics", []), [])
        valid_metrics = [metric.value for metric in EvaluationMetric]
        for metric in default_metrics:
            if metric not in valid_metrics:
                raise ValueError(f"无效的评估指标: {metric}，有效指标: {valid_metrics}")

    def _on_config_updated(self, config_updates: Mapping[str, object]) -> None:
        """配置更新回调

        Args:
            config_updates: 更新的配置项

        """
        # 更新评估配置
        if "default_metrics" in config_updates:
            self._default_metrics = _string_list(
                config_updates["default_metrics"],
                self._default_metrics,
            )
            self._logger.info("更新默认评估指标: %s", self._default_metrics)

        if "evaluation_threshold" in config_updates:
            self._evaluation_threshold = _float_config(
                config_updates,
                "evaluation_threshold",
                self._evaluation_threshold,
            )
            self._logger.info("更新评估阈值: %s", self._evaluation_threshold)

        if "enable_cross_validation" in config_updates:
            self._enable_cross_validation = _bool_config(
                config_updates,
                "enable_cross_validation",
                self._enable_cross_validation,
            )
            self._logger.info("更新交叉验证设置: %s", self._enable_cross_validation)

        if "cv_folds" in config_updates:
            self._cv_folds = _int_config(config_updates, "cv_folds", self._cv_folds)
            self._logger.info("更新交叉验证折数: %s", self._cv_folds)

    def _perform_health_check(self) -> JsonDict:
        """执行子类特定的健康检查

        Returns:
            健康检查结果字典

        """
        health_status = {
            "evaluator_status": "healthy",
            "evaluation_history_count": len(self._evaluation_history),
            "model_rankings_count": len(self._model_rankings),
            "config_valid": True,
            "metrics_available": len(self._default_metrics) > 0,
        }

        try:
            # 检查配置有效性
            self._validate_config_impl()
        except TRAINING_EVALUATOR_RECOVERABLE_EXCEPTIONS as e:
            health_status["config_valid"] = False
            health_status["config_error"] = str(e)
            health_status["evaluator_status"] = "unhealthy"

        # 检查评估历史是否过多（可能影响性能）
        if len(self._evaluation_history) > 1000:
            health_status["warning"] = "评估历史记录过多，建议清理"

        return health_status
