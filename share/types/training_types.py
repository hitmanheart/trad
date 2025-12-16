#!/usr/bin/env python3
"""训练评估类型定义

定义训练、评估、模型管理等相关的枚举类型
"""

from enum import Enum


class TrainingMode(Enum):
    """训练模式枚举"""

    REINFORCEMENT_LEARNING = "reinforcement_learning"
    SUPERVISED_LEARNING = "supervised_learning"
    HYBRID_LEARNING = "hybrid_learning"
    TRANSFER_LEARNING = "transfer_learning"


class TrainingStatus(Enum):
    """训练状态枚举"""

    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ModelType(Enum):
    """模型类型枚举"""

    PYTORCH = "pytorch"  # PyTorch模型
    STABLE_BASELINES = "sb3"  # Stable-Baselines3模型
    CUSTOM = "custom"  # 自定义模型
    NEURAL_NETWORK = "neural_network"  # 神经网络模型

    @classmethod
    def from_string(cls, value: str) -> "ModelType":
        """从字符串创建ModelType实例

        Args:
            value: 字符串值

        Returns:
            ModelType: 对应的枚举值

        Raises:
            ValueError: 当字符串值无效时
        """
        mapping = {
            "pytorch": cls.PYTORCH,
            "sb3": cls.STABLE_BASELINES,
            "custom": cls.CUSTOM,
            "neural_network": cls.NEURAL_NETWORK,
            "rl": cls.STABLE_BASELINES,  # 兼容性映射
            "sl": cls.PYTORCH,  # 兼容性映射
        }
        if value in mapping:
            return mapping[value]
        raise ValueError(f"Invalid ModelType value: {value}")


class TrainingTaskType(Enum):
    """训练任务类型枚举"""

    STAGE_ONE = "stage_one"
    STAGE_TWO = "stage_two"
    MODEL_TRAINING = "model_training"
    MARKET_JUDGE_TRAINING = "market_judge_training"
    RISK_MODEL_TRAINING = "risk_model_training"
    ROLE_TRAINING = "role_training"
    SINGLE_TRAINING = "single_training"


class TrainingTaskStatus(Enum):
    """训练任务状态枚举"""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TrainingTaskPriority(Enum):
    """训练任务优先级枚举"""

    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


class RewardType(Enum):
    """奖励类型枚举"""

    PROFIT_BASED = "profit_based"           # 基于利润的奖励
    RISK_ADJUSTED = "risk_adjusted"         # 风险调整奖励
    SHARPE_BASED = "sharpe_based"          # 基于夏普比率的奖励
    DRAWDOWN_PENALTY = "drawdown_penalty"   # 回撤惩罚
    CONSISTENCY = "consistency"             # 一致性奖励
    DIVERSIFICATION = "diversification"     # 多样化奖励
    CUSTOM = "custom"                       # 自定义奖励


__all__ = [
    "TrainingMode",
    "TrainingStatus",
    "ModelType",
    "TrainingTaskType",
    "TrainingTaskStatus",
    "TrainingTaskPriority",
    "RewardType",
]
