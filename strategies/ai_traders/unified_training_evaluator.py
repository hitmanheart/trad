"""统一训练评估器（Training Domain，去除对 zcore/zinfra 的依赖）。

约束：
- 训练域只允许依赖 share 契约与本目录内实现；
- 不允许静默降级：缺少评估所需依赖时必须显式失败（抛错或返回失败 EvaluationResult）。
"""

from __future__ import annotations

import logging
import warnings
from datetime import datetime
from typing import Any

from share.contracts.evaluation_contracts import (
    EvaluationConfig,
    EvaluationMode,
    EvaluationRequest,
    EvaluationResult,
    EvaluatorType,
)
from share.contracts.unified_evaluator_schema import PerformanceMetrics
from share.interfaces import IModelEvaluator

from .evaluators import evaluate_rl_enhanced, evaluate_supervised_enhanced

logger = logging.getLogger(__name__)


class UnifiedTrainingEvaluator:
    """训练域内统一评估器：以 share.contracts 为唯一 I/O 契约口径。"""

    def __init__(
        self,
        *,
        evaluator: IModelEvaluator | None = None,
        config: dict[str, Any] | None = None,
        reward_config: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        self.config = dict(config) if isinstance(config, dict) else {}
        self.reward_config = dict(reward_config) if isinstance(reward_config, dict) else {}
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")
        self.evaluation_cache: dict[str, Any] = {}

        if reward_config:
            self.config.update({"reward_config": reward_config})
        for key, value in kwargs.items():
            self.config[key] = value

        self._evaluator = evaluator

    def set_model_evaluator(self, evaluator: IModelEvaluator) -> None:
        if evaluator is None:
            raise ValueError("evaluator is required")
        self._evaluator = evaluator

    def evaluate(
        self,
        request: EvaluationRequest | dict[str, Any] | EvaluationConfig,
        model_or_engine: Any = None,
        test_data: Any = None,
        **kwargs: Any,
    ) -> EvaluationResult:
        start_time = datetime.now()

        config = self._normalize_request_to_config(request)
        self.logger.info("开始评估，类型: %s", getattr(config.evaluator_type, "value", str(config.evaluator_type)))

        try:
            # 训练域内的增强评估：保留原有函数式路径（只依赖 share + third-party）
            if config.evaluator_type == EvaluatorType.RL_UNIFIED:
                result = evaluate_rl_enhanced(
                    model_or_engine,
                    test_data,
                    config,
                    enhanced_config=dict(kwargs.get("enhanced_config") or {}),
                )
            elif config.evaluator_type in [EvaluatorType.SSOT, EvaluatorType.BACKTEST, EvaluatorType.SUPERVISED_UNIFIED]:
                result = evaluate_supervised_enhanced(
                    model_or_engine,
                    test_data if isinstance(test_data, dict) else {"X": test_data, "y": None},
                    config,
                    enhanced_config=dict(kwargs.get("enhanced_config") or {}),
                )
            else:
                # 对非训练域增强评估类型，走注入的 IModelEvaluator（由服务层提供实现）
                if self._evaluator is None:
                    raise RuntimeError(
                        "IModelEvaluator is not injected; "
                        "wire a concrete evaluator in service layer and inject into UnifiedTrainingEvaluator."
                    )
                result = self._evaluator.evaluate(config=config, model_obj=model_or_engine, trace_id=kwargs.get("trace_id"))

            end_time = datetime.now()
            duration = (end_time - start_time).total_seconds()
            result.evaluation_start_time = start_time
            result.evaluation_end_time = end_time
            result.evaluation_duration_seconds = duration
            self.logger.info("评估完成，耗时: %.2f 秒", duration)
            return result

        except Exception as exc:  # noqa: BLE001
            self.logger.error("评估过程出错: %s", exc)
            return EvaluationResult(
                evaluator_type=getattr(config, "evaluator_type", EvaluatorType.SSOT),
                evaluation_mode=getattr(config, "evaluation_mode", EvaluationMode.TRAINING),
                success=False,
                error_message=str(exc),
                performance_metrics=PerformanceMetrics(),
                portfolio_history=[],
                trade_history=[],
                evaluation_start_time=start_time,
                evaluation_end_time=datetime.now(),
                evaluation_duration_seconds=0.0,
            )

    def _normalize_request_to_config(self, request: EvaluationRequest | dict[str, Any] | EvaluationConfig) -> EvaluationConfig:
        if isinstance(request, dict):
            return self._dict_to_config(request)
        if isinstance(request, EvaluationRequest):
            return request.config
        return request

    def _dict_to_config(self, payload: dict[str, Any]) -> EvaluationConfig:
        evaluator_type = payload.get("evaluator_type", EvaluatorType.SSOT)
        if isinstance(evaluator_type, str):
            evaluator_type = EvaluatorType(evaluator_type)

        evaluation_mode = payload.get("evaluation_mode", EvaluationMode.TRAINING)
        if isinstance(evaluation_mode, str):
            evaluation_mode = EvaluationMode(evaluation_mode)

        return EvaluationConfig(
            evaluator_type=evaluator_type,
            evaluation_mode=evaluation_mode,
            symbol=str(payload.get("symbol") or "DEFAULT"),
            start_date=str(payload.get("start_date") or "2023-01-01"),
            end_date=str(payload.get("end_date") or "2023-12-31"),
            initial_capital=float(payload.get("initial_capital") or 100000.0),
            strategy_config=dict(payload.get("strategy_config") or {}),
            evaluator_specific_config=dict(payload.get("evaluator_specific_config") or {}),
            metadata=dict(payload.get("metadata") or {}),
        )


def create_unified_evaluator(config: dict | None = None) -> UnifiedTrainingEvaluator:
    """过渡期兼容函数（计划废弃）。"""
    warnings.warn(
        "create_unified_evaluator已废弃，请直接使用UnifiedTrainingEvaluator",
        DeprecationWarning,
        stacklevel=2,
    )
    return UnifiedTrainingEvaluator(config=config or {})


__all__ = ["UnifiedTrainingEvaluator", "create_unified_evaluator"]
