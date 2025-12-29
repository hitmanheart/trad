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

from strategies.ai_traders.unified_training_engine import TrainingConfig, TrainingResult, UnifiedTrainingEngine

from .expert_models import ExpertModelFactory
from .gating_network import GatingNetwork
from .moe_coordinator import MoECoordinator
from .moe_metrics_collector import MoEMetricsCollector
from .moe_model_persistence_extension import MoEModelPersistenceExtension
from .moe_training_data_pipeline import MoEDataPipeline
from .training_context import TrainingError, training_mode_context

logger = logging.getLogger(__name__)


from .moe_training_types import MoETrainingConfig, MoETrainingData, MoETrainingResult
from .moe_training_engine_api_mixin import MoETrainingEngineApiMixin
from .moe_training_engine_lifecycle_mixin import MoETrainingEngineLifecycleMixin
from .moe_training_engine_build_mixin import MoETrainingEngineBuildMixin
from .moe_training_engine_data_mixin import MoETrainingEngineDataMixin
from .moe_training_engine_train_flow_mixin import MoETrainingEngineTrainFlowMixin
from .moe_training_engine_train_epoch_mixin import MoETrainingEngineTrainEpochMixin
from .moe_training_engine_train_metrics_mixin import MoETrainingEngineTrainMetricsMixin
from .moe_training_engine_persistence_mixin import MoETrainingEnginePersistenceMixin

class MoETrainingEngine(
    MoETrainingEngineApiMixin,
    MoETrainingEngineLifecycleMixin,
    MoETrainingEngineBuildMixin,
    MoETrainingEngineDataMixin,
    MoETrainingEngineTrainFlowMixin,
    MoETrainingEngineTrainEpochMixin,
    MoETrainingEngineTrainMetricsMixin,
    MoETrainingEnginePersistenceMixin,
    UnifiedTrainingEngine,
):
    """Mixture of Experts (MoE) 训练引擎（组合类）。

    说明：
    - 具体实现拆分到同目录的 *mixin.py 中；此类仅负责组合与对外稳定入口。
    - UnifiedTrainingEngine 位于 MRO 末尾，供 mixin super() 链调用。
    """

    pass

__all__ = [
    "MoETrainingConfig",
    "MoETrainingData",
    "MoETrainingEngine",
    "MoETrainingResult",
]
