"""
文件路径：strategies/moe/moe_training_engine_lifecycle_mixin.py
文件名：moe_training_engine_lifecycle_mixin.py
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

class MoETrainingEngineLifecycleMixin:
    # 组合类会提供/消费这些属性；此处仅用于 mypy 契约对齐，不改变运行时语义。
    config_manager: Any | None
    data_manager: Any | None
    model_manager: Any | None
    last_training_time: str | None

    def start_training(self) -> bool:
        if getattr(self, "is_training", False):
            return False

        try:
            # Contract: if config_manager provides get_moe_config(), prefer it.
            # Fallback: legacy generic get_config("moe", {}).
            if self.config_manager and hasattr(self.config_manager, "get_moe_config"):
                cfg = self.config_manager.get_moe_config()  # type: ignore[attr-defined]
            else:
                cfg = self.config_manager.get_config("moe", {}) if self.config_manager else {}
            data = self.data_manager.get_training_data() if self.data_manager else []
            if not data:
                return False

            metrics = self.model_manager.train_model(data, cfg) if self.model_manager else {}
            if isinstance(metrics, dict):
                self.training_metrics = metrics
            self.is_training = True
            self.last_training_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            return True

        except Exception as e:
            # 按单测契约：用 role_training_engines.logger 记录错误
            try:
                from strategies.ai_traders import role_training_engines

                role_logger = getattr(role_training_engines, "logger", logger)
                role_logger.error("MoE training failed: %s", e)
            except Exception:
                logger.error("MoE training failed: %s", e)
            self.is_training = False
            return False

    def stop_training(self) -> bool:
        if not getattr(self, "is_training", False):
            return False
        self.is_training = False
        return True

    def get_training_status(self) -> dict[str, Any]:
        return {
            "is_training": bool(getattr(self, "is_training", False)),
            "last_training_time": getattr(self, "last_training_time", None),
        }

    def update_training_config(self, config: dict[str, Any]) -> bool:
        if not isinstance(config, dict):
            return False
        allowed_keys = {"training_batch_size", "learning_rate"}
        if not set(config.keys()).issubset(allowed_keys):
            return False
        self.training_config = config
        return True

    def get_training_metrics(self) -> dict[str, Any]:
        return getattr(self, "training_metrics", {}) or {}

    def reset_training_metrics(self) -> bool:
        self.training_metrics = {}
        return True

    def validate_training_data(self, data: Any) -> bool:
        if not isinstance(data, list):
            return False
        for item in data:
            if not isinstance(item, dict):
                return False
            if "features" not in item or "target" not in item:
                return False
        return True

    def preprocess_training_data(self, data: Any) -> Any:
        return data

    def set_progress_callback(self, callback: Any) -> None:
        self._progress_callback = callback

    def _notify_progress(self, progress_data: dict[str, Any]) -> None:
        cb = getattr(self, "_progress_callback", None)
        if callable(cb):
            cb(progress_data)

    # ==================== 契约测试要求的持久化/配置辅助方法（最小实现） ====================
