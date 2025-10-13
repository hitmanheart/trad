#!/usr/bin/env python3
"""MoE专家模型标准化接口

定义专家模型的标准接口，确保所有专家模型具有一致的调用方式
支持预测、置信度评估、性能反馈等核心功能
"""

import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class ExpertType(Enum):
    """专家类型枚举"""

    STABLE = "stable"                    # 稳健型专家
    OPPORTUNISTIC = "opportunistic"      # 机会型专家
    TREND = "trend"                     # 趋势型专家
    EXPLORER = "explorer"               # 探索型专家
    CUSTOM = "custom"                   # 自定义专家


class ActionType(Enum):
    """交易动作类型"""

    BUY = "buy"                         # 买入
    SELL = "sell"                       # 卖出
    HOLD = "hold"                       # 持有
    STRONG_BUY = "strong_buy"           # 强烈买入
    STRONG_SELL = "strong_sell"         # 强烈卖出


@dataclass
class ExpertPrediction:
    """专家预测结果
    
    标准化的专家预测输出格式，包含预测动作、置信度、收益预期等信息
    """

    # 核心预测信息
    action: ActionType | str       # 预测动作
    confidence: float                    # 置信度 (0-1)
    expected_return: float               # 预期收益率
    risk_score: float                   # 风险评分 (0-1)

    # 扩展信息
    reasoning: str = ""                  # 决策理由
    probability_distribution: dict[str, float] = field(default_factory=dict)  # 动作概率分布
    feature_importance: dict[str, float] = field(default_factory=dict)        # 特征重要性

    # 元数据
    expert_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    expert_type: ExpertType | None = None
    prediction_timestamp: datetime = field(default_factory=datetime.now)
    model_version: str = "1.0"
    trace_id: str | None = None
    selected_stocks: list[str] = field(default_factory=list)

    # 技术指标
    technical_signals: dict[str, Any] = field(default_factory=dict)
    market_regime: str | None = None
    volatility_forecast: float | None = None

    # 质量控制
    prediction_quality: float = 1.0     # 预测质量评分 (0-1)
    uncertainty: float = 0.0            # 不确定性 (0-1)

    def __post_init__(self):
        """后处理验证"""
        # 确保置信度在有效范围内
        self.confidence = max(0.0, min(1.0, self.confidence))
        self.risk_score = max(0.0, min(1.0, self.risk_score))
        self.prediction_quality = max(0.0, min(1.0, self.prediction_quality))
        self.uncertainty = max(0.0, min(1.0, self.uncertainty))

        # 转换动作类型
        if isinstance(self.action, str):
            try:
                self.action = ActionType(self.action.lower())
            except ValueError:
                self.action = ActionType.HOLD

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            "action": (
                self.action.value
                if isinstance(self.action, ActionType)
                else str(self.action)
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
    """模型信息"""

    model_id: str
    model_name: str
    model_type: ExpertType
    version: str
    training_date: datetime | None = None
    last_update: datetime | None = None
    performance_metrics: dict[str, float] = field(default_factory=dict)
    hyperparameters: dict[str, Any] = field(default_factory=dict)
    feature_names: list[str] = field(default_factory=list)
    is_trained: bool = False
    is_active: bool = True

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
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
    """性能反馈"""

    prediction_id: str
    actual_return: float
    prediction_accuracy: float          # 预测准确性 (0-1)
    risk_adjusted_return: float         # 风险调整收益
    sharpe_ratio: float | None = None
    max_drawdown: float | None = None
    feedback_timestamp: datetime = field(default_factory=datetime.now)
    additional_metrics: dict[str, float] = field(default_factory=dict)


class IExpertModel(ABC):
    """专家模型标准接口
    
    所有专家模型必须实现此接口，确保统一的调用方式和行为
    """

    @abstractmethod
    def predict(self, features: dict[str, Any], **kwargs) -> ExpertPrediction:
        """执行预测
        
        Args:
            features: 输入特征字典
            **kwargs: 额外参数
            
        Returns:
            标准化的专家预测结果

        """

    @abstractmethod
    def get_model_info(self) -> ModelInfo:
        """获取模型信息
        
        Returns:
            模型信息对象

        """

    @abstractmethod
    def update_weights(self, performance_feedback: PerformanceFeedback) -> bool:
        """根据性能反馈更新模型权重
        
        Args:
            performance_feedback: 性能反馈信息
            
        Returns:
            更新是否成功

        """

    @abstractmethod
    def get_confidence_threshold(self) -> float:
        """获取置信度阈值
        
        Returns:
            置信度阈值 (0-1)

        """

    @abstractmethod
    def is_ready(self) -> bool:
        """检查模型是否准备就绪
        
        Returns:
            模型是否可用

        """

    # 可选实现的方法
    def validate_features(self, features: dict[str, Any]) -> bool:
        """验证输入特征
        
        Args:
            features: 输入特征
            
        Returns:
            特征是否有效

        """
        return True

    def get_feature_importance(self) -> dict[str, float]:
        """获取特征重要性
        
        Returns:
            特征重要性字典，key为特征名，value为重要性分数(0-1)

        """
        if not hasattr(self, "_feature_importance") or not self._feature_importance:
            # 如果没有缓存的特征重要性，返回空字典
            return {}

        # 标准化重要性分数到0-1范围
        total_importance = sum(self._feature_importance.values())
        if total_importance == 0:
            return {}

        return {
            feature: importance / total_importance
            for feature, importance in self._feature_importance.items()
        }

    def explain_prediction(self, prediction: ExpertPrediction) -> str:
        """解释预测结果
        
        Args:
            prediction: 预测结果
            
        Returns:
            预测解释文本

        """
        return prediction.reasoning

    def get_supported_actions(self) -> list[ActionType]:
        """获取支持的动作类型
        
        Returns:
            支持的动作类型列表

        """
        return list(ActionType)

    def calibrate_confidence(self, raw_confidence: float, features: dict[str, Any]) -> float:
        """校准置信度
        
        Args:
            raw_confidence: 原始置信度
            features: 输入特征
            
        Returns:
            校准后的置信度

        """
        return max(0.0, min(1.0, raw_confidence))

    def get_prediction_latency(self) -> float:
        """获取预测延迟（毫秒）
        
        Returns:
            预测延迟

        """
        return 0.0

    def warm_up(self) -> bool:
        """模型预热
        
        Returns:
            预热是否成功

        """
        return True


class IExpertEnsemble(ABC):
    """专家集成接口
    
    用于管理多个专家模型的集成
    """

    @abstractmethod
    def add_expert(self, expert: IExpertModel, weight: float = 1.0) -> bool:
        """添加专家模型
        
        Args:
            expert: 专家模型实例
            weight: 专家权重
            
        Returns:
            添加是否成功

        """

    @abstractmethod
    def remove_expert(self, expert_id: str) -> bool:
        """移除专家模型
        
        Args:
            expert_id: 专家ID
            
        Returns:
            移除是否成功

        """

    @abstractmethod
    def get_ensemble_prediction(self, features: dict[str, Any]) -> ExpertPrediction:
        """获取集成预测结果
        
        Args:
            features: 输入特征
            
        Returns:
            集成预测结果

        """

    @abstractmethod
    def update_expert_weights(self, weight_updates: dict[str, float]) -> bool:
        """更新专家权重
        
        Args:
            weight_updates: 权重更新字典 {expert_id: new_weight}
            
        Returns:
            更新是否成功

        """

    @abstractmethod
    def get_expert_weights(self) -> dict[str, float]:
        """获取专家权重
        
        Returns:
            专家权重字典

        """


# 工厂函数和实用工具

def create_expert_prediction(action: ActionType | str,
                           confidence: float,
                           expected_return: float,
                           risk_score: float,
                           **kwargs) -> ExpertPrediction:
    """创建专家预测结果的便捷函数
    
    Args:
        action: 预测动作
        confidence: 置信度
        expected_return: 预期收益
        risk_score: 风险评分
        **kwargs: 其他参数
        
    Returns:
        专家预测结果

    """
    return ExpertPrediction(
        action=action,
        confidence=confidence,
        expected_return=expected_return,
        risk_score=risk_score,
        **kwargs,
    )


def validate_expert_interface(expert: Any) -> bool:
    """验证对象是否实现了专家接口
    
    Args:
        expert: 待验证的对象
        
    Returns:
        是否实现了接口

    """
    required_methods = ["predict", "get_model_info", "update_weights",
                       "get_confidence_threshold", "is_ready"]

    for method in required_methods:
        if not hasattr(expert, method) or not callable(getattr(expert, method)):
            return False

    return True


def merge_predictions(predictions: list[ExpertPrediction],
                     weights: list[float] | None = None) -> ExpertPrediction:
    """合并多个专家预测结果
    
    Args:
        predictions: 专家预测列表
        weights: 权重列表，如果为None则使用等权重
        
    Returns:
        合并后的预测结果

    """
    if not predictions:
        raise ValueError("预测列表不能为空")

    if weights is None:
        weights = [1.0 / len(predictions)] * len(predictions)

    if len(weights) != len(predictions):
        raise ValueError("权重数量必须与预测数量相等")

    # 归一化权重
    total_weight = sum(weights)
    if total_weight == 0:
        weights = [1.0 / len(predictions)] * len(predictions)
    else:
        weights = [w / total_weight for w in weights]

    # 计算加权平均
    weighted_confidence = sum(p.confidence * w for p, w in zip(predictions, weights, strict=False))
    weighted_expected_return = sum(
        p.expected_return * w
        for p, w in zip(predictions, weights, strict=False)
    )
    weighted_risk_score = sum(p.risk_score * w for p, w in zip(predictions, weights, strict=False))

    # 选择最高置信度的动作
    best_prediction = max(predictions, key=lambda p: p.confidence)

    # 合并特征重要性
    merged_feature_importance = {}
    for prediction, weight in zip(predictions, weights, strict=False):
        for feature, importance in prediction.feature_importance.items():
            if feature not in merged_feature_importance:
                merged_feature_importance[feature] = 0.0
            merged_feature_importance[feature] += importance * weight

    return ExpertPrediction(
        action=best_prediction.action,
        confidence=weighted_confidence,
        expected_return=weighted_expected_return,
        risk_score=weighted_risk_score,
        reasoning=f"集成预测：{len(predictions)}个专家",
        feature_importance=merged_feature_importance,
        expert_type=ExpertType.CUSTOM,
        model_version="ensemble_v1.0",
        trace_id=best_prediction.trace_id,
        selected_stocks=[],
    )


class MoEExplainabilityInterface:
    """MoE可解释性接口
    
    提供MoE模型的可解释性功能，包括特征重要性分析、专家选择解释等
    """

    def __init__(self):
        """初始化可解释性接口"""
        self.feature_importance_cache = {}
        self.expert_selection_history = []

    def get_feature_importance(self) -> dict[str, float]:
        """获取特征重要性
        
        Returns:
            特征重要性字典，键为特征名，值为重要性分数

        """
        return self.feature_importance_cache.copy()

    def explain_expert_selection(self, features: dict[str, Any]) -> dict[str, Any]:
        """解释专家选择过程
        
        Args:
            features: 输入特征
            
        Returns:
            专家选择解释信息

        """
        return {
            "selected_experts": [],
            "selection_weights": {},
            "selection_reasoning": "基于输入特征的专家选择",
            "confidence_scores": {},
        }

    def get_model_interpretability_report(self) -> dict[str, Any]:
        """获取模型可解释性报告
        
        Returns:
            包含模型可解释性信息的报告

        """
        return {
            "feature_importance": self.get_feature_importance(),
            "expert_utilization": {},
            "decision_patterns": {},
            "model_transparency_score": 0.8,
        }
