"""已弃用并保留的 IModelEvaluator 注入适配器。

旧调用方可沿原接口注入评估函数。新的交易计划离线评估调用方使用
UnifiedTrainingEvaluator，路由见 docs/howto/evaluation_entrypoints.md。

约束：
- 训练域不可直接依赖 zcore/zinfra/config/news 等实现层；
- 本实现作为“服务层适配器”，允许依赖实现层，但必须 fail-fast。
"""

from __future__ import annotations

from collections.abc import Callable

from share.contracts.evaluation_contracts import (
    EvaluationConfig,
    EvaluationMode,
    EvaluationResult,
    EvaluatorType,
)
from share.contracts.unified_evaluator_schema import PerformanceMetrics
from share.interfaces import IModelEvaluator


class CallableModelEvaluator(IModelEvaluator):
    """使用注入的 evaluator_func 执行评估的适配器。"""

    def __init__(
        self,
        *,
        evaluator_func: Callable[[object, EvaluationConfig, str | None], EvaluationResult]
        | None = None,
    ) -> None:
        self._evaluator_func = evaluator_func

    def evaluate(
        self,
        *,
        config: EvaluationConfig,
        model_obj: object,
        trace_id: str | None = None,
    ) -> EvaluationResult:
        if config is None:
            raise ValueError("config is required")
        if model_obj is None:
            raise ValueError("model_obj is required")

        if self._evaluator_func is None:
            raise RuntimeError(
                "CallableModelEvaluator requires evaluator_func injection; "
                "wire a concrete evaluation pipeline in zservices and inject it here."
            )
        return self._evaluator_func(model_obj, config, trace_id)


def build_fail_fast_evaluation_result(
    *, config: EvaluationConfig, error_message: str
) -> EvaluationResult:
    """用于测试/排障的显式失败结果构造器（不作为默认降级路径）。"""
    return EvaluationResult(
        evaluator_type=getattr(config, "evaluator_type", EvaluatorType.SSOT),
        evaluation_mode=getattr(config, "evaluation_mode", EvaluationMode.BACKTEST),
        success=False,
        error_message=str(error_message),
        performance_metrics=PerformanceMetrics(),
        portfolio_history=[],
        trade_history=[],
        metadata={"fail_fast": True},
    )


__all__ = ["CallableModelEvaluator", "build_fail_fast_evaluation_result"]
