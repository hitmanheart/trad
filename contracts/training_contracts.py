"""训练契约定义 - 统一训练参数结构

定义标准化的训练参数结构，为参数渐进统一奠定基础。
确保训练配置的类型安全、验证完整和向后兼容。

设计原则：
1. 参数渐进统一：支持现有参数格式的无缝迁移
2. 类型安全：使用pydantic进行参数验证和类型检查
3. 向后兼容：提供遗留参数转换机制
4. 扩展性：支持算法特定参数的灵活配置
"""

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from zinfra.base.audit import generate_trace_id


class TrainingAlgorithm(Enum):
    """训练算法类型枚举"""

    PPO = "ppo"
    SAC = "sac"
    DQN = "dqn"
    SUPERVISED = "supervised"
    HYBRID = "hybrid"


class TrainingMode(Enum):
    """训练模式枚举"""

    REINFORCEMENT_LEARNING = "reinforcement_learning"
    SUPERVISED_LEARNING = "supervised_learning"
    HYBRID_LEARNING = "hybrid_learning"
    TRANSFER_LEARNING = "transfer_learning"


class TrainingConfig(BaseModel):
    """统一训练配置结构
    
    提供标准化的训练参数结构，支持多种算法和训练模式。
    通过参数验证确保配置的正确性和完整性。
    """

    model_config = ConfigDict(
        validate_assignment=True,
        extra="allow",  # 允许额外字段以支持扩展
        use_enum_values=False,  # 保持枚举对象，不转换为字符串
    )

    # 基本训练参数
    algorithm: TrainingAlgorithm = Field(..., description="训练算法类型")
    training_mode: TrainingMode = Field(
        default=TrainingMode.REINFORCEMENT_LEARNING, description="训练模式",
    )
    epochs: int = Field(default=100, ge=1, le=10000, description="训练轮数")
    batch_size: int = Field(default=32, ge=1, le=1024, description="批次大小")
    learning_rate: float = Field(default=0.001, gt=0, le=1.0, description="学习率")

    # 强化学习专用参数
    rl_params: dict[str, Any] | None = Field(default=None, description="强化学习参数")

    # 监督学习专用参数
    sl_params: dict[str, Any] | None = Field(default=None, description="监督学习参数")

    # 评估参数
    evaluation_episodes: int = Field(default=100, ge=1, le=10000, description="评估回合数")
    validation_split: float = Field(default=0.2, ge=0.0, le=0.5, description="验证集比例")

    # 模型参数
    model_params: dict[str, Any] = Field(default_factory=dict, description="模型特定参数")

    # 环境参数
    env_params: dict[str, Any] = Field(default_factory=dict, description="环境配置参数")

    # 系统参数
    device: str = Field(default="cpu", description="计算设备")
    seed: int | None = Field(default=None, description="随机种子")
    save_path: str | None = Field(default=None, description="模型保存路径")

    # 兼容性参数转换
    legacy_params: dict[str, Any] | None = Field(default=None, description="遗留参数兼容")

    # 审计字段
    trace_id: str = Field(default_factory=generate_trace_id, description="追踪ID")
    created_at: datetime = Field(default_factory=datetime.utcnow, description="创建时间")
    created_by: str | None = Field(default=None, description="创建者")

    @model_validator(mode="after")
    def validate_training_params(self):
        """验证训练参数并提供默认值"""
        # 如果是强化学习模式且rl_params为空，提供默认参数
        if (self.training_mode == TrainingMode.REINFORCEMENT_LEARNING and
            self.rl_params is None):
            if self.algorithm == TrainingAlgorithm.PPO:
                self.rl_params = {
                    "n_steps": 2048,
                    "gamma": 0.99,
                    "gae_lambda": 0.95,
                    "clip_range": 0.2,
                    "ent_coef": 0.0,
                    "vf_coef": 0.5,
                    "max_grad_norm": 0.5,
                }
            elif self.algorithm == TrainingAlgorithm.SAC:
                self.rl_params = {
                    "buffer_size": 1000000,
                    "learning_starts": 100,
                    "batch_size": 256,
                    "tau": 0.005,
                    "gamma": 0.99,
                    "train_freq": 1,
                    "gradient_steps": 1,
                }

        # 如果是监督学习模式且sl_params为空，提供默认参数
        if (self.training_mode == TrainingMode.SUPERVISED_LEARNING and
            self.sl_params is None):
            self.sl_params = {
                "optimizer": "adam",
                "loss_function": "mse",
                "early_stopping": True,
                "patience": 10,
                "min_delta": 0.001,
                "monitor": "val_loss",
            }

        return self


class EvaluationMetrics(BaseModel):
    """评估指标结构
    
    标准化的训练评估指标，支持多种评估维度。
    """

    model_config = ConfigDict(
        validate_assignment=True,
        extra="allow",
    )

    # 基础指标
    accuracy: float | None = Field(default=None, ge=0.0, le=1.0, description="准确率")
    loss: float | None = Field(default=None, ge=0.0, description="损失值")

    # 强化学习指标
    mean_reward: float | None = Field(default=None, description="平均奖励")
    std_reward: float | None = Field(default=None, ge=0.0, description="奖励标准差")
    episode_length: float | None = Field(default=None, ge=0.0, description="平均回合长度")

    # 监督学习指标
    precision: float | None = Field(default=None, ge=0.0, le=1.0, description="精确率")
    recall: float | None = Field(default=None, ge=0.0, le=1.0, description="召回率")
    f1_score: float | None = Field(default=None, ge=0.0, le=1.0, description="F1分数")

    # 通用指标
    training_time: float = Field(default=0.0, ge=0.0, description="训练耗时(秒)")
    convergence_epoch: int | None = Field(default=None, ge=0, description="收敛轮数")

    # 数据质量指标
    sample_count: int = Field(default=0, ge=0, description="样本数量")
    validation_score: float | None = Field(default=None, description="验证分数")

    # 审计字段
    evaluated_at: datetime = Field(default_factory=datetime.utcnow, description="评估时间")
    evaluator_version: str = Field(default="1.0.0", description="评估器版本")


class TrainingResult(BaseModel):
    """统一训练结果结构
    
    标准化的训练结果，包含模型、指标、评估等完整信息。
    """

    model_config = ConfigDict(
        validate_assignment=True,
        extra="allow",
        arbitrary_types_allowed=True,  # 允许任意类型的model字段
    )

    # 训练状态
    success: bool = Field(..., description="训练是否成功")

    # 训练产物
    model: Any | None = Field(default=None, description="训练后的模型")
    model_path: str | None = Field(default=None, description="模型保存路径")

    # 训练指标
    metrics: dict[str, float] = Field(default_factory=dict, description="训练指标")

    # 评估结果
    evaluation: EvaluationMetrics | None = Field(default=None, description="评估结果")

    # 训练历史
    history: dict[str, list[float]] = Field(default_factory=dict, description="训练历史")

    # 元数据
    metadata: dict[str, Any] = Field(default_factory=dict, description="训练元数据")

    # 错误信息
    error_message: str | None = Field(default=None, description="错误信息")

    # 审计字段
    training_time: float = Field(default=0.0, ge=0.0, description="训练耗时(秒)")
    trace_id: str = Field(default_factory=generate_trace_id, description="追踪ID")
    completed_at: datetime = Field(default_factory=datetime.utcnow, description="完成时间")


class ParameterMigrationInfo(BaseModel):
    """参数迁移信息
    
    记录参数转换和迁移的详细信息，用于审计和调试。
    """

    model_config = ConfigDict(
        validate_assignment=True,
        extra="allow",
    )

    source_format: str = Field(..., description="源参数格式")
    target_format: str = Field(..., description="目标参数格式")
    conversion_rules: dict[str, str] = Field(default_factory=dict, description="转换规则")
    migrated_fields: list[str] = Field(default_factory=list, description="已迁移字段")
    skipped_fields: list[str] = Field(default_factory=list, description="跳过字段")
    warnings: list[str] = Field(default_factory=list, description="转换警告")

    # 审计字段
    migration_id: str = Field(default_factory=generate_trace_id, description="迁移ID")
    migrated_at: datetime = Field(default_factory=datetime.utcnow, description="迁移时间")
    migrated_by: str = Field(default="parameter_converter", description="迁移工具")


# 导出所有契约类型
__all__ = [
    "EvaluationMetrics",
    "ParameterMigrationInfo",
    "TrainingAlgorithm",
    "TrainingConfig",
    "TrainingMode",
    "TrainingResult",
]
