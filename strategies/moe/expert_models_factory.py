"""
文件路径：strategies/moe/expert_models_factory.py
文件名：expert_models_factory.py
主要职责：专家工厂/兼容适配/集成构建（从 expert_models.py 拆分，保持对外 import surface 不变）。
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from config.unified_config_v2 import get_moe_detailed_config
from .interfaces import (
    ActionType,
    ExpertPrediction,
    ExpertType,
    IExpertModel,
    ModelInfo,
    PerformanceFeedback,
    create_expert_prediction,
)
from zinfra.logging.log_config import get_logger

from .expert_models_base import BaseExpert, ExpertPerformance
from .expert_models_opportunistic import OpportunisticExpert
from .expert_models_stable import StableExpert
from .expert_models_trend import TrendExpert

logger = get_logger(__name__)

class CompatibilityExpert(IExpertModel):
    """轻量专家：用于测试/兼容路径，输出简单分数与置信度。"""

    def __init__(self, expert_type: ExpertType):
        self.expert_type = expert_type
        self.is_trained = False
        self._model_info = ModelInfo(
            model_id=f"{expert_type.value}_compat",
            model_name=f"{expert_type.value}_expert",
            model_type=expert_type,
            version="compat-1.0",
        )

    def predict(self, features: dict[str, Any], **kwargs: Any) -> ExpertPrediction:
        """返回标准化 ExpertPrediction。

        说明：
        - IExpertModel 的 SSOT 契约是 `predict(features: dict[str, Any]) -> ExpertPrediction`。
        - 该兼容专家用于缺省/测试路径，不参与真实策略逻辑；因此输出稳定、可解释、无副作用。
        """
        trace_id = None
        if isinstance(features, dict):
            trace_id = features.get("trace_id")

        return create_expert_prediction(
            action=ActionType.HOLD,
            confidence=0.5,
            expected_return=0.0,
            risk_score=0.5,
            expert_type=self.expert_type,
            model_version=self._model_info.version,
            trace_id=trace_id if isinstance(trace_id, str) else None,
            reasoning="CompatibilityExpert: hold (compat path)",
        )

    def get_model_info(self) -> ModelInfo:
        return self._model_info

    def update_weights(self, performance_feedback: PerformanceFeedback) -> bool:  # noqa: D401
        return True

    def get_confidence_threshold(self) -> float:  # noqa: D401
        return 0.5

    def is_ready(self) -> bool:  # noqa: D401
        return True


class ExpertModelFactory:
    """专家模型工厂"""

    @staticmethod
    def _resolve_requested_expert_types(config: dict[str, Any]) -> list[ExpertType]:
        """解析本次需要创建的专家集合。

        规则：
        - 若显式给了 `expert_types`，优先按其创建；
        - 否则退回当前正式默认集合：stable / trend / opportunistic；
        - 非法值忽略，避免把历史/脏配置直接扩散成运行时异常。
        """
        default_types = [
            ExpertType.STABLE,
            ExpertType.TREND,
            ExpertType.OPPORTUNISTIC,
        ]

        raw_types = config.get("expert_types")
        if not isinstance(raw_types, list):
            return default_types

        resolved: list[ExpertType] = []
        for raw in raw_types:
            try:
                resolved_type = raw if isinstance(raw, ExpertType) else ExpertType(str(raw))
            except Exception:
                continue
            if resolved_type not in resolved:
                resolved.append(resolved_type)

        return resolved or default_types

    @staticmethod
    def create_expert(expert_type: ExpertType | str, config: dict[str, Any]) -> BaseExpert | IExpertModel:
        """创建专家模型实例

        Args:
            expert_type: 专家类型枚举
            config: 专家配置

        Returns:
            专家模型实例

        """
        # 兼容非 dict 配置（例如测试传入的 config_manager/Mock）：返回轻量专家
        if not isinstance(config, dict):
            return CompatibilityExpert(
                expert_type if isinstance(expert_type, ExpertType) else ExpertType(expert_type),
            )

        if isinstance(expert_type, str):
            try:
                expert_type = ExpertType(expert_type)
            except Exception as e:
                raise ValueError(f"不支持的专家类型: {expert_type}") from e

        # 对尚无专用实现的专家类型使用兼容专家
        if expert_type in {ExpertType.VALUE, ExpertType.MOMENTUM, ExpertType.VOLATILITY}:
            return CompatibilityExpert(expert_type)

        if expert_type == ExpertType.STABLE:
            from .expert_models_stable import StableExpert

            cfg = dict(config)
            cfg.setdefault("enable_news_policy_features", False)
            # 边界说明：这里复用的是历史 MoE 稳健专家兼容壳，不是正式 4 trader runtime 主链。
            return StableExpert(cfg)
        if expert_type == ExpertType.OPPORTUNISTIC:
            from .expert_models_opportunistic import OpportunisticExpert

            return OpportunisticExpert(config)
        if expert_type == ExpertType.TREND:
            from .expert_models_trend import TrendExpert

            return TrendExpert(config)
        if expert_type == ExpertType.EXPLORER:
            # `EXPLORER` 当前不属于正式默认 MoE 专家有效能力；避免继续静默借用 trend 专家壳。
            # 这里显式回退到轻量 CompatibilityExpert，减少“类型很多、实际都借同一个壳”的误导。
            return CompatibilityExpert(ExpertType.EXPLORER)
        if expert_type == ExpertType.CUSTOM:
            # `CUSTOM` 不属于正式默认专家集合，也不应再静默借道 stable legacy 兼容壳。
            # 这里改为显式返回轻量 CompatibilityExpert，避免继续扩大 StableTrader 的历史兼容面。
            return CompatibilityExpert(ExpertType.CUSTOM)
        raise ValueError(f"不支持的专家类型: {getattr(expert_type, 'value', expert_type)}")

    @staticmethod
    def create_all_experts(config: dict[str, Any] | None = None) -> dict[str, BaseExpert | IExpertModel]:
        """创建所有专家模型

        Args:
            config: 可选的配置字典

        Returns:
            专家模型字典

        """
        if config is None:
            config = {}

        # 从MoE配置中获取专家配置
        try:
            detailed_config = get_moe_detailed_config()
            if detailed_config and "expert_models" in detailed_config:
                expert_configs = detailed_config["expert_models"]
            else:
                expert_configs = {}
        except Exception as e:
            logger.warning(f"加载专家配置失败，使用默认配置: {e}")
            expert_configs = {}

        experts = {}
        expert_types = ExpertModelFactory._resolve_requested_expert_types(config)

        for expert_type in expert_types:
            try:
                # 合并配置
                expert_config = {
                    **expert_configs.get(f"{expert_type.value}_expert", {}),
                    **config.get(expert_type.value, {}),
                }

                expert = ExpertModelFactory.create_expert(expert_type, expert_config)
                experts[expert_type.value] = expert

                logger.info(f"成功创建{expert_type.value}专家模型")

            except Exception as e:
                logger.error(f"创建{expert_type.value}专家模型失败: {e}")

        return experts


# 便捷函数
def create_expert_ensemble(config: dict[str, Any] | None = None) -> dict[str, BaseExpert | IExpertModel]:
    """创建专家集合的便捷函数

    Args:
        config: 可选的配置字典

    Returns:
        专家模型字典

    """
    return ExpertModelFactory.create_all_experts(config)


def get_expert_predictions(
    experts: dict[str, BaseExpert | IExpertModel],
    market_data: pd.DataFrame,
    market_env: dict[str, Any],
    stock_features: dict[str, Any],
    trace_id: str | None = None,
) -> dict[str, ExpertPrediction]:
    """获取所有专家的预测结果

    Args:
        experts: 专家模型字典
        market_data: 市场数据
        market_env: 市场环境
        stock_features: 股票特征
        trace_id: 审计追踪ID

    Returns:
        专家预测结果字典

    """
    predictions = {}

    for expert_name, expert in experts.items():
        try:
            if isinstance(expert, BaseExpert):
                prediction = expert.predict(market_data, market_env, stock_features, trace_id)
            else:
                features = {
                    "data": market_data,
                    "market_env": market_env,
                    "stock_features": stock_features,
                    "trace_id": trace_id,
                }
                prediction = expert.predict(features)
            predictions[expert_name] = prediction
        except Exception as e:
            logger.error(f"专家{expert_name}预测失败: {e}")

    return predictions


# 导出所有专家类和工厂类
__all__ = [
    "BaseExpert",
    "ExpertModelFactory",
    "ExpertPrediction",
    "OpportunisticExpert",
    "StableExpert",
    "TrendExpert",
]
