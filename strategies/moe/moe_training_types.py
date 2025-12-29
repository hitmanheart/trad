"""
文件路径：strategies/moe/moe_training_types.py
文件名：moe_training_types.py
主要职责：MoETrainingEngine 相关的配置/数据/结果结构体定义（从 moe_training_engine.py 拆分）。
"""

"""MoE训练引擎 - 负责混合专家模型的训练和优化

该模块实现了MoE模型的完整训练流程，包括：
- 联合训练模式：同时训练专家网络和门控网络
- 分阶段训练模式：先训练专家网络，再训练门控网络
- 专家专用训练模式：仅训练专家网络
"""

import copy
import json
import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, TypedDict, cast
from unittest.mock import Mock

import pandas as pd
import torch
import torch.nn.functional as F
from torch import nn
from torch.utils.data import DataLoader, TensorDataset

from share.types.training_types import ModelType
from strategies.ai_traders.unified_training_engine import (
    TrainingConfig,
    TrainingMode,
    TrainingResult,
    UnifiedTrainingEngine,
)

from .expert_models import ExpertModelFactory
from .gating_network import GatingNetwork
from .moe_coordinator import MoECoordinator
from .moe_metrics_collector import MoEMetricsCollector
from .moe_model_persistence_extension import MoEModelPersistenceExtension
from .moe_training_data_pipeline import MoEDataPipeline
from .training_context import TrainingError, training_mode_context

logger = logging.getLogger(__name__)


class _ExpertMetrics(TypedDict):
    expert_accuracies: list[float]
    expert_losses: list[float]
    avg_expert_accuracy: float
    avg_expert_loss: float
    expert_diversity: float
    expert_utilization: list[float]
    best_expert_idx: int
    worst_expert_idx: int
    expert_performance_gap: float


@dataclass
class MoETrainingConfig(TrainingConfig):
    """MoE训练配置"""

    # UnifiedTrainingEngine SSOT contract fields (provide defaults for MoE).
    mode: TrainingMode = TrainingMode.SUPERVISED_LEARNING
    model_type: ModelType = ModelType.PYTORCH

    # 兼容字段：契约测试会传入 algorithm（不影响既有训练逻辑）
    algorithm: Any | None = None

    # 基础训练配置
    epochs: int = 100
    batch_size: int = 256
    learning_rate: float = 0.001
    validation_split: float = 0.2
    early_stopping_patience: int = 5

    # MoE特有配置
    num_experts: int = 8
    expert_capacity: int = 32
    load_balancing_weight: float = 0.01
    router_z_loss_weight: float = 0.001

    # 门控网络配置
    gating_hidden_dims: list[int] = field(default_factory=lambda: [64, 32])
    gating_dropout: float = 0.1

    # 专家模型配置
    expert_hidden_dims: list[int] = field(default_factory=lambda: [128, 64])
    expert_dropout: float = 0.2

    # 学习率调度
    lr_scheduler_type: str = "cosine"
    lr_warmup_steps: int = 100

    # 损失权重
    prediction_loss_weight: float = 1.0
    auxiliary_loss_weight: float = 0.1

    # 正则化
    weight_decay: float = 0.01
    gradient_clip_norm: float = 1.0

    # 早停和保存
    save_best_model: bool = True
    model_save_path: str = "models/moe"

    # 审计配置
    stage: str = "moe_training"
    enable_audit: bool = True
    audit_config: dict[str, Any] = field(default_factory=dict)


@dataclass
class MoETrainingData:
    """MoE训练数据"""

    market_features: pd.DataFrame
    stock_features: pd.DataFrame
    labels: pd.Series
    historical_selections: pd.DataFrame = field(default_factory=lambda: pd.DataFrame())
    performance_labels: pd.DataFrame = field(default_factory=lambda: pd.DataFrame())
    feature_metadata: dict[str, Any] = field(default_factory=dict)
    data_version: str = "1.0"


@dataclass
class MoETrainingResult:
    """MoE训练结果（对齐统一训练结果契约并补充 MoE 特有指标）"""

    # 基础训练结果字段（与统一训练结果保持一致）
    success: bool = False
    model: Any | None = None
    metrics: dict[str, Any] = field(default_factory=dict)
    history: dict[str, list[float]] = field(default_factory=dict)
    model_path: str | None = None
    model_paths: dict[str, str] = field(default_factory=dict)
    error_message: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    training_time: float | None = None

    # MoE 训练特有字段
    final_loss: float | None = None
    best_accuracy: float | None = None
    epochs_trained: int | None = None
    expert_utilization: list[float] = field(default_factory=list)
    gating_entropy: float | None = None
    load_balancing_loss: float | None = None




__all__ = [
    "MoETrainingConfig",
    "MoETrainingData",
    "MoETrainingResult",
]
