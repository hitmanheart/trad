"""Share 契约占位实现（fail-fast）。

说明：
- zinfra 层不允许依赖 zservices；因此对于需要由 zservices 提供的实现，
  在 zinfra 侧仅注册"明确失败"的占位符，确保缺失能力不会静默降级。
"""

from __future__ import annotations

from typing import NoReturn

from share.contracts.evaluation_contracts import EvaluationConfig
from share.interfaces import IModelEvaluator, INewsFeatureProvider


class MissingModelEvaluator(IModelEvaluator):
    def evaluate(
        self,
        *,
        config: EvaluationConfig,
        model_obj: object,
        trace_id: str | None = None,
    ) -> NoReturn:
        raise RuntimeError(
            "IModelEvaluator is not registered with a concrete implementation; "
            "register a zservices-side evaluator and override the placeholder."
        )


class MissingNewsFeatureProvider(INewsFeatureProvider):
    def get_news_policy_impact(
        self, symbol: str, start_date: str, end_date: str
    ) -> NoReturn:
        raise RuntimeError(
            "INewsFeatureProvider is not registered with a concrete implementation; "
            "register a zservices-side provider and override the placeholder."
        )


__all__ = ["MissingModelEvaluator", "MissingNewsFeatureProvider"]
