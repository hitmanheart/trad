"""zcore.training - 核心训练模块

提供统一的训练基础设施，包括：
- TrainingCoordinator: 训练协调器
- TrainingEvaluator: 训练评估器
- RewardMechanism: 奖励机制
- ModelSelector: 模型选择器
"""

# 向后兼容导入
from share.types.performance_types import EvaluationMetric

from .model_selector import ModelInfo, ModelSelector, ModelStatus, SelectionCriteria
from .reward_mechanism import RewardFunction, RewardMechanism, RewardSignal, RewardType
from .training_coordinator import TrainingCoordinator, TrainingStatus, TrainingTask
from .training_evaluator import EvaluationResult, ModelProtocol, TrainingEvaluator

__all__ = [
    # 训练协调器
    "TrainingCoordinator",
    "TrainingStatus",
    "TrainingTask",

    # 训练评估器
    "TrainingEvaluator",
    "EvaluationMetric",
    "EvaluationResult",
    "ModelProtocol",

    # 奖励机制
    "RewardMechanism",
    "RewardType",
    "RewardSignal",
    "RewardFunction",

    # 模型选择器
    "ModelSelector",
    "ModelStatus",
    "SelectionCriteria",
    "ModelInfo",
]
