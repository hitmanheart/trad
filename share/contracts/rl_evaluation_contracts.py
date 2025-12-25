"""RL评估专用契约定义

本模块定义了强化学习(RL)评估所需的专用配置契约，
扩展了基础评估配置以支持RL特有的评估参数。
"""

from dataclasses import dataclass, field
from typing import Any

from share.contracts.evaluation_contracts import EvaluationConfig


@dataclass
class RLEvaluationConfig(EvaluationConfig):
    """RL评估专用配置

    继承自EvaluationConfig，新增RL评估特有的配置参数。
    支持多轮评估、确定性策略、渲染控制等RL评估场景。

    Attributes:
        n_eval_episodes: 评估轮数，默认10轮
        deterministic: 是否使用确定性策略，默认True
        render: 是否渲染环境，默认False（生产环境建议关闭）
        callback: 自定义回调函数，用于评估过程中的自定义逻辑
        reward_threshold: 奖励阈值，用于早停或成功判定
        return_episode_rewards: 是否返回每轮的奖励详情，默认True

    """

    # RL评估轮数控制
    n_eval_episodes: int = 10

    # 策略确定性控制
    deterministic: bool = True

    # 环境渲染控制（生产环境建议关闭）
    render: bool = False

    # 自定义回调函数
    callback: Any = None

    # 奖励阈值（用于早停或成功判定）
    reward_threshold: float | None = None

    # 是否返回每轮奖励详情
    return_episode_rewards: bool = True

    def __post_init__(self):
        """后初始化验证"""
        super().__post_init__()

        # 验证评估轮数
        if self.n_eval_episodes <= 0:
            raise ValueError(f"评估轮数必须大于0，当前值: {self.n_eval_episodes}")


@dataclass
class EnhancedIndividualConfig:
    """增强版个体配置契约（融合111目录标准）

    融合111目录的RL个体配置标准，支持更丰富的模型参数配置。
    保持与现有系统的兼容性，同时扩展111目录的高级特性。

    Attributes:
        model_type: RL算法类型，如PPO、A2C、DQN等
        learning_rate: 学习率
        batch_size: 批次大小
        policy_kwargs: 策略网络参数（111目录标准）
        algorithm_kwargs: 算法特定参数（111目录标准）
        network_arch: 网络架构配置（111目录标准）
        hyperparams: 其他超参数（兼容性字段）

    """

    # 基础配置（现有标准）
    model_type: str = "PPO"
    learning_rate: float = 3e-4
    batch_size: int = 64

    # 111目录标准扩展 - 策略网络参数
    policy_kwargs: dict[str, Any] = field(
        default_factory=lambda: {
            "net_arch": [64, 64],  # 网络架构
            "activation_fn": "tanh",  # 激活函数
            "features_extractor_class": None,  # 特征提取器类
            "features_extractor_kwargs": {},  # 特征提取器参数
            "normalize_images": True,  # 图像归一化
            "optimizer_class": None,  # 优化器类
            "optimizer_kwargs": {},  # 优化器参数
        }
    )

    # 111目录标准扩展 - 算法特定参数
    algorithm_kwargs: dict[str, Any] = field(
        default_factory=lambda: {
            "gamma": 0.99,  # 折扣因子
            "gae_lambda": 0.95,  # GAE lambda参数
            "clip_range": 0.2,  # PPO裁剪范围
            "ent_coef": 0.0,  # 熵系数
            "vf_coef": 0.5,  # 价值函数系数
            "max_grad_norm": 0.5,  # 梯度裁剪
            "target_kl": None,  # 目标KL散度
            "n_epochs": 10,  # 训练轮数
            "n_steps": 2048,  # 每次更新的步数
        }
    )

    # 111目录标准扩展 - 网络架构配置
    network_arch: dict[str, Any] = field(
        default_factory=lambda: {
            "hidden_sizes": [64, 64],  # 隐藏层大小
            "activation": "tanh",  # 激活函数
            "dropout_rate": 0.0,  # Dropout率
            "layer_norm": False,  # 是否使用层归一化
            "shared_layers": True,  # 是否共享层
        }
    )

    # 兼容性字段（保持现有系统兼容）
    hyperparams: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        """后初始化验证和标准化"""
        # 验证模型类型
        valid_models = ["PPO", "A2C", "DQN", "SAC", "TD3", "DDPG"]
        if self.model_type.upper() not in valid_models:
            raise ValueError(f"不支持的模型类型: {self.model_type}，支持的类型: {valid_models}")

        # 标准化模型类型
        self.model_type = self.model_type.upper()

        # 验证学习率
        if self.learning_rate <= 0:
            raise ValueError(f"学习率必须大于0，当前值: {self.learning_rate}")

        # 验证批次大小
        if self.batch_size <= 0:
            raise ValueError(f"批次大小必须大于0，当前值: {self.batch_size}")

        # 合并hyperparams到对应字段（向后兼容）
        if self.hyperparams:
            # 将hyperparams中的参数合并到对应的专用字段
            for key, value in self.hyperparams.items():
                if key in ["gamma", "gae_lambda", "clip_range", "ent_coef", "vf_coef"]:
                    self.algorithm_kwargs[key] = value
                elif key in ["net_arch", "activation_fn"]:
                    self.policy_kwargs[key] = value
                elif key in ["hidden_sizes", "activation", "dropout_rate"]:
                    self.network_arch[key] = value

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式（兼容现有系统）"""
        return {
            "model_type": self.model_type,
            "learning_rate": self.learning_rate,
            "batch_size": self.batch_size,
            "policy_kwargs": self.policy_kwargs,
            "algorithm_kwargs": self.algorithm_kwargs,
            "network_arch": self.network_arch,
            "hyperparams": self.hyperparams,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EnhancedIndividualConfig":
        """从字典创建配置实例（兼容现有系统）"""
        # 处理hyperparams中的基础参数（向后兼容）
        hyperparams = data.get("hyperparams", {})

        # 优先使用直接指定的参数，其次使用hyperparams中的参数，最后使用默认值
        learning_rate = data.get("learning_rate")
        if learning_rate is None:
            learning_rate = hyperparams.get("learning_rate", 3e-4)

        batch_size = data.get("batch_size")
        if batch_size is None:
            batch_size = hyperparams.get("batch_size", 64)

        return cls(
            model_type=data.get("model_type", "PPO"),
            learning_rate=learning_rate,
            batch_size=batch_size,
            policy_kwargs=data.get("policy_kwargs", {}),
            algorithm_kwargs=data.get("algorithm_kwargs", {}),
            network_arch=data.get("network_arch", {}),
            hyperparams=hyperparams,
        )
