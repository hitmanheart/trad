"""
文件路径：strategies/moe/moe_training_engine_build_mixin.py
文件名：moe_training_engine_build_mixin.py
主要职责：MoETrainingEngine 的拆分实现（从 moe_training_engine.py 超大文件拆分，保持语义不变）。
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

class MoETrainingEngineBuildMixin:
    # 组合类会提供/消费这些属性；此处仅用于 mypy 契约对齐，不改变运行时语义。
    config: TrainingConfig
    moe_config: Any | None
    trader_id: str

    def _get_gating_config(self) -> dict[str, Any]:
        return {
            "gating_hidden_dims": getattr(self.config, "gating_hidden_dims", []),
            "gating_dropout": getattr(self.config, "gating_dropout", 0.0),
        }

    def _get_expert_configs(self) -> dict[str, Any]:
        return {
            "num_experts": getattr(self.config, "num_experts", None),
            "expert_hidden_dims": getattr(self.config, "expert_hidden_dims", []),
            "expert_dropout": getattr(self.config, "expert_dropout", 0.0),
        }

    def _get_coordinator_config(self) -> dict[str, Any]:
        return {
            "load_balancing_weight": getattr(self.config, "load_balancing_weight", 0.0),
            "expert_capacity": getattr(self.config, "expert_capacity", None),
        }

    def _validate_config(self):
        """验证配置参数"""
        if not self.config:
            raise ValueError("配置不能为空")

        num_experts = getattr(self.config, "num_experts", None)
        if num_experts is None or int(num_experts) <= 0:
            raise ValueError("专家数量必须大于0")

        expert_capacity = getattr(self.config, "expert_capacity", None)
        if expert_capacity is None or int(expert_capacity) <= 0:
            raise ValueError("专家容量必须大于0")

        if self.trader_id is None or str(self.trader_id).strip() == "":
            raise ValueError("trader_id 不能为空")

    def _create_expert_models(self) -> dict[str, nn.Module]:
        """创建专家模型"""
        # 如果 moe_config 存在，使用其配置创建 PyTorch 模型
        if self.moe_config:
            experts: dict[str, nn.Module] = {}
            for i in range(self.moe_config.num_experts):
                # 简化的专家模型
                expert = nn.Sequential(
                    nn.Linear(self.moe_config.input_dim, self.moe_config.hidden_dim),
                    nn.ReLU(),
                    nn.Linear(self.moe_config.hidden_dim, self.moe_config.output_dim),
                )
                experts[f"expert_{i}"] = expert
            return experts
        # 如果没有 moe_config，创建简单的模拟专家模型
        expert_models: dict[str, nn.Module] = {}
        num_experts = getattr(self.config, "num_experts", 4)  # 默认4个专家
        for i in range(num_experts):
            expert = nn.Sequential(
                nn.Linear(10, 20),
                nn.ReLU(),
                nn.Linear(20, 1),
            )
            expert_models[f"expert_{i}"] = expert
        return expert_models

    def _create_gating_network(self) -> GatingNetwork:
        """创建门控网络"""
        if self.moe_config:
            return GatingNetwork(
                input_dim=int(getattr(self.moe_config, "input_dim", 32) or 32),
                num_experts=int(getattr(self.moe_config, "num_experts", 3) or 3),
                hidden_dims=[int(getattr(self.moe_config, "gating_hidden_dim", 64) or 64)],
                dropout_rate=float(getattr(self.config, "gating_dropout", 0.1) or 0.1),
                enable_attention=bool(getattr(self.config, "enable_attention", True)),
                enable_audit=bool(getattr(self.config, "enable_audit", True)),
            )

        return GatingNetwork(
            input_dim=10,
            num_experts=int(getattr(self.config, "num_experts", 4) or 4),
            hidden_dims=[20],
            dropout_rate=float(getattr(self.config, "gating_dropout", 0.1) or 0.1),
            enable_attention=bool(getattr(self.config, "enable_attention", True)),
            enable_audit=bool(getattr(self.config, "enable_audit", True)),
        )

    def _create_moe_coordinator(self):
        """创建MoE协调器"""
        return "moe_coordinator_instance"

    def _create_metrics_collector(self):
        """创建指标收集器"""
        return "metrics_collector_instance"

    def _create_data_pipeline(self):
        """创建数据管道"""
        # 迁移期默认关闭占位管道，避免误调用缺失方法
        return None

    def _create_persistence(self):
        """创建持久化组件"""
        from .moe_model_persistence_extension import get_moe_persistence_extension

        return get_moe_persistence_extension()
