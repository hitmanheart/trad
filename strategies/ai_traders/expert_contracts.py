"""
文件路径: strategies/ai_traders/expert_contracts.py
文件名: expert_contracts.py
文件职责: 收口 BaseEnvTrader 等 trader 兼容预测面共用的专家预测契约与轻量工具
"""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import TypedDict, Unpack

JsonDict = dict[str, object]


class ExpertType(Enum):
    """兼容预测契约里的专家类型枚举。"""

    STABLE = "stable"
    OPPORTUNISTIC = "opportunistic"
    TREND = "trend"
    VALUE = "value"
    MOMENTUM = "momentum"
    VOLATILITY = "volatility"
    EXPLORER = "explorer"
    CUSTOM = "custom"


class ActionType(Enum):
    """标准化交易动作类型。"""

    BUY = "buy"
    SELL = "sell"
    HOLD = "hold"
    STRONG_BUY = "strong_buy"
    STRONG_SELL = "strong_sell"


class ExpertPredictionKwargs(TypedDict, total=False):
    reasoning: str
    probability_distribution: dict[str, float]
    feature_importance: dict[str, float]
    expert_id: str
    expert_type: ExpertType | None
    prediction_timestamp: datetime
    model_version: str
    trace_id: str | None
    selected_stocks: list[str]
    technical_signals: JsonDict
    market_regime: str | None
    volatility_forecast: float | None
    prediction_quality: float
    uncertainty: float


@dataclass
class ExpertPrediction:
    """标准化专家预测输出。"""

    action: ActionType | str
    confidence: float
    expected_return: float
    risk_score: float
    reasoning: str = ""
    probability_distribution: dict[str, float] = field(default_factory=dict)
    feature_importance: dict[str, float] = field(default_factory=dict)
    expert_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    expert_type: ExpertType | None = None
    prediction_timestamp: datetime = field(default_factory=datetime.now)
    model_version: str = "1.0"
    trace_id: str | None = None
    selected_stocks: list[str] = field(default_factory=list)
    technical_signals: JsonDict = field(default_factory=dict)
    market_regime: str | None = None
    volatility_forecast: float | None = None
    prediction_quality: float = 1.0
    uncertainty: float = 0.0

    def __post_init__(self) -> None:
        self.confidence = max(0.0, min(1.0, self.confidence))
        self.risk_score = max(0.0, min(1.0, self.risk_score))
        self.prediction_quality = max(0.0, min(1.0, self.prediction_quality))
        self.uncertainty = max(0.0, min(1.0, self.uncertainty))

        if isinstance(self.action, str):
            try:
                self.action = ActionType(self.action.lower())
            except ValueError:
                self.action = ActionType.HOLD

    def to_dict(self) -> JsonDict:
        return {
            "action": (
                self.action.value if isinstance(self.action, ActionType) else str(self.action)
            ),
            "confidence": self.confidence,
            "expected_return": self.expected_return,
            "risk_score": self.risk_score,
            "reasoning": self.reasoning,
            "probability_distribution": self.probability_distribution,
            "feature_importance": self.feature_importance,
            "expert_id": self.expert_id,
            "expert_type": self.expert_type.value if self.expert_type else None,
            "prediction_timestamp": self.prediction_timestamp.isoformat(),
            "model_version": self.model_version,
            "trace_id": self.trace_id,
            "selected_stocks": self.selected_stocks,
            "technical_signals": self.technical_signals,
            "market_regime": self.market_regime,
            "volatility_forecast": self.volatility_forecast,
            "prediction_quality": self.prediction_quality,
            "uncertainty": self.uncertainty,
        }


@dataclass
class ModelInfo:
    """统一模型信息结构。"""

    model_id: str
    model_name: str
    model_type: ExpertType
    version: str
    training_date: datetime | None = None
    last_update: datetime | None = None
    performance_metrics: dict[str, float] = field(default_factory=dict)
    hyperparameters: JsonDict = field(default_factory=dict)
    feature_names: list[str] = field(default_factory=list)
    is_trained: bool = False
    is_active: bool = True

    def to_dict(self) -> JsonDict:
        return {
            "model_id": self.model_id,
            "model_name": self.model_name,
            "model_type": self.model_type.value if self.model_type else None,
            "version": self.version,
            "training_date": self.training_date.isoformat() if self.training_date else None,
            "last_update": self.last_update.isoformat() if self.last_update else None,
            "performance_metrics": self.performance_metrics,
            "hyperparameters": self.hyperparameters,
            "feature_names": self.feature_names,
            "is_trained": self.is_trained,
            "is_active": self.is_active,
        }


@dataclass
class PerformanceFeedback:
    """统一性能反馈结构。"""

    prediction_id: str
    actual_return: float
    prediction_accuracy: float
    risk_adjusted_return: float
    sharpe_ratio: float | None = None
    max_drawdown: float | None = None
    feedback_timestamp: datetime = field(default_factory=datetime.now)
    additional_metrics: dict[str, float] = field(default_factory=dict)


class IExpertModel(ABC):
    """统一专家预测接口。"""

    @abstractmethod
    def predict(self, features: Mapping[str, object], **kwargs: object) -> ExpertPrediction:
        """执行标准化预测。"""

    @abstractmethod
    def get_model_info(self) -> ModelInfo:
        """获取模型元信息。"""

    @abstractmethod
    def update_weights(self, performance_feedback: PerformanceFeedback) -> bool:
        """根据反馈更新内部权重。"""

    @abstractmethod
    def get_confidence_threshold(self) -> float:
        """获取置信度阈值。"""

    @abstractmethod
    def is_ready(self) -> bool:
        """检查模型是否准备就绪。"""

    def validate_features(self, features: Mapping[str, object]) -> bool:
        return True

    def get_feature_importance(self) -> dict[str, float]:
        feature_importance = getattr(self, "_feature_importance", None)
        if not feature_importance:
            return {}
        total_importance = sum(feature_importance.values())
        if total_importance == 0:
            return {}
        return {
            feature: importance / total_importance
            for feature, importance in feature_importance.items()
        }

    def explain_prediction(self, prediction: ExpertPrediction) -> str:
        return prediction.reasoning

    def get_supported_actions(self) -> list[ActionType]:
        return list(ActionType)

    def calibrate_confidence(self, raw_confidence: float, features: Mapping[str, object]) -> float:
        return max(0.0, min(1.0, raw_confidence))

    def get_prediction_latency(self) -> float:
        return 0.0

    def warm_up(self) -> bool:
        return True


def create_expert_prediction(
    action: ActionType | str,
    confidence: float,
    expected_return: float,
    risk_score: float,
    **kwargs: Unpack[ExpertPredictionKwargs],
) -> ExpertPrediction:
    """创建标准化专家预测结果。"""

    return ExpertPrediction(
        action=action,
        confidence=confidence,
        expected_return=expected_return,
        risk_score=risk_score,
        **kwargs,
    )
