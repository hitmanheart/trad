"""
文件路径：strategies/moe/moe_training_engine_persistence_mixin.py
文件名：moe_training_engine_persistence_mixin.py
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
from typing import TYPE_CHECKING, Any, TypedDict, cast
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

class MoETrainingEnginePersistenceMixin:
    # 组合类会提供/消费这些属性；此处仅用于 mypy 契约对齐，不改变运行时语义。
    config: TrainingConfig
    trader_id: str
    persistence: MoEModelPersistenceExtension | None
    moe_training_history: list[dict[str, Any]]
    gating_network: GatingNetwork | None
    moe_config: Any | None
    moe_coordinator: MoECoordinator | None

    if TYPE_CHECKING:
        def _create_persistence(self) -> MoEModelPersistenceExtension: ...
        def _create_expert_models(self) -> dict[str, nn.Module]: ...
        def create_model(self, **kwargs: Any) -> Any: ...

    def _save_expert_models(self, experts: list[nn.Module]) -> dict[str, str]:
        """保存专家模型 - 使用统一持久化系统"""
        expert_paths = {}
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        for i, expert in enumerate(experts):
            expert_id = f"expert_{i}"
            # 修复行太长问题
            if self.trader_id:
                model_id = f"{self.trader_id}_{expert_id}_{timestamp}"
            else:
                model_id = f"{expert_id}_{timestamp}"

            try:
                persistence = self.persistence or self._create_persistence()
                self.persistence = persistence

                # 使用MoEModelPersistenceExtension保存专家模型
                path = persistence.save_expert_model(
                    expert=expert,
                    expert_id=expert_id,
                    model_id=model_id,
                    trainer_id=self.trader_id or "moe_trainer",
                    training_config=self.config.__dict__
                    if hasattr(self.config, "__dict__")
                    else {},
                    training_metrics=self.moe_training_history[-1]
                    if self.moe_training_history
                    else {},
                )
                expert_paths[expert_id] = path
                logger.info(f"专家模型 {expert_id} 保存成功: {path}")

            except Exception as e:
                logger.error(f"专家模型 {expert_id} 保存失败: {e}")
                # 回退到简单保存方式
                models_dir = Path(self._get_expert_models_path())
                models_dir.mkdir(parents=True, exist_ok=True)
                fallback_path = models_dir / f"expert_{i}.pth"
                torch.save(expert.state_dict(), fallback_path)
                expert_paths[expert_id] = str(fallback_path)
                logger.info(f"专家模型 {expert_id} 使用回退方式保存: {fallback_path}")

        return expert_paths

    def _load_expert_models(self) -> list[nn.Module]:
        """加载专家模型"""
        experts_dict = self._create_expert_models()
        experts = list(experts_dict.values())
        models_dir = Path(self._get_expert_models_path())

        for i, expert in enumerate(experts):
            path = models_dir / f"expert_{i}.pth"
            if path.exists():
                expert.load_state_dict(torch.load(path))
            else:
                logger.warning(f"专家模型 {i} 不存在: {path}")

        return experts

    def _save_gating_network(self, gating_network: GatingNetwork) -> str:
        """保存门控网络 - 使用统一持久化系统"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        # 修复行太长问题
        if self.trader_id:
            model_id = f"{self.trader_id}_gating_{timestamp}"
        else:
            model_id = f"gating_{timestamp}"

        try:
            persistence = self.persistence or self._create_persistence()
            self.persistence = persistence

            # 使用MoEModelPersistenceExtension保存门控网络
            path = persistence.save_gating_network(
                gating_network=gating_network,
                model_id=model_id,
                trainer_id=self.trader_id or "moe_trainer",
                training_config=self.config.__dict__ if hasattr(self.config, "__dict__") else {},
                training_metrics=self.moe_training_history[-1] if self.moe_training_history else {},
            )
            logger.info(f"门控网络保存成功: {path}")
            return path

        except Exception as e:
            logger.error(f"门控网络保存失败，使用回退方式: {e}")
            # 回退到简单保存方式
            fallback_path = self._get_gating_network_path()
            Path(fallback_path).parent.mkdir(parents=True, exist_ok=True)
            torch.save(gating_network.state_dict(), fallback_path)
            logger.info(f"门控网络使用回退方式保存: {fallback_path}")
            return fallback_path

    def _validate_gating_network(
        self,
        gating_network: GatingNetwork,
        experts: list[nn.Module],
        val_loader: DataLoader,
    ) -> dict[str, float]:
        """验证门控网络"""
        gating_network.eval()
        for expert in experts:
            expert.eval()

        total_loss = 0.0
        correct = 0
        total = 0

        with torch.no_grad():
            for features, targets in val_loader:
                # 专家输出
                expert_outputs_list = []
                for expert in experts:
                    expert_output = expert(features)
                    expert_outputs_list.append(expert_output)

                expert_outputs_tensor = torch.stack(expert_outputs_list, dim=1)

                # 门控输出
                gating_weights = gating_network(features)
                gating_probs = F.softmax(gating_weights, dim=-1)

                # MoE输出
                gating_probs_expanded = gating_probs.unsqueeze(-1)
                moe_output = torch.sum(expert_outputs_tensor * gating_probs_expanded, dim=1)

                # 计算指标
                loss = F.cross_entropy(moe_output, targets)
                total_loss += loss.item()

                predictions = torch.argmax(moe_output, dim=1)
                correct += (predictions == targets).sum().item()
                total += targets.size(0)

        return {
            "val_loss": total_loss / len(val_loader),
            "val_accuracy": correct / total,
        }

    def _compute_load_balancing_loss(self, gating_probs: torch.Tensor) -> torch.Tensor:
        """计算负载均衡损失"""
        # 计算每个专家的平均使用率
        expert_usage = torch.mean(gating_probs, dim=0)  # [num_experts]
        ideal_usage = 1.0 / gating_probs.size(-1)
        return torch.sum((expert_usage - ideal_usage) ** 2)

    def _get_expert_models_path(self) -> str:
        """获取专家模型路径"""
        return "models/experts/"

    def _get_gating_network_path(self) -> str:
        """获取门控网络路径"""
        return "models/gating_network.pth"

    def _get_model_paths(self) -> dict[str, str]:
        """获取模型路径"""
        return {
            "experts": self._get_expert_models_path(),
            "gating": self._get_gating_network_path(),
        }

    def save_model(
        self, model_path: str | None = None, model_name: str | None = None, **kwargs: Any
    ) -> bool:
        """保存模型（对齐 UnifiedTrainingEngine.save_model 契约）。"""
        try:
            # 兼容：优先使用显式参数，其次 kwargs 兼容调用方
            name_from_kwargs = kwargs.get("model_name")
            model_name = str(model_name or name_from_kwargs or "")
            path = str(model_path or "")

            if not path and not model_name:
                logger.error("save_model 需要提供 model_path 或 kwargs['model_name']")
                return False

            target_id = path or model_name
            logger.info(f"保存模型到: {target_id}")

            persistence = self.persistence or self._create_persistence()
            self.persistence = persistence

            coordinator = self.moe_coordinator
            if not isinstance(coordinator, MoECoordinator):
                coordinator = self.create_model()
            if not isinstance(coordinator, MoECoordinator):
                raise RuntimeError("MoETrainingEngine.save_model requires MoECoordinator")

            from .moe_model_persistence_extension import MoEModelMetadata

            training_config = self.config.__dict__ if hasattr(self.config, "__dict__") else {}
            moe_metadata = MoEModelMetadata(
                num_experts=int(getattr(self.config, "num_experts", 0) or 0),
                expert_types=[
                    f"expert_{i}" for i in range(int(getattr(self.config, "num_experts", 0) or 0))
                ],
                gating_strategy="unknown",
                input_dim=int(getattr(self.moe_config, "input_dim", 0) or 0),
                gating_network_config={
                    "hidden_dims": getattr(self.config, "gating_hidden_dims", [])
                },
                expert_configs={
                    "default": {"hidden_dims": getattr(self.config, "expert_hidden_dims", [])}
                },
                coordinator_config={"trainer_id": self.trader_id or "moe_trainer"},
                training_mode="joint",
                joint_training_epochs=int(getattr(self.config, "epochs", 0) or 0),
                gating_training_epochs=0,
                expert_training_epochs=0,
                gating_metrics={},
                expert_metrics={},
                joint_metrics={},
            )

            saved_path = persistence.save_moe_coordinator(
                coordinator=coordinator,
                model_id=target_id,
                trainer_id=self.trader_id or "moe_trainer",
                training_config=training_config,
                moe_metadata=moe_metadata,
                storage_mode="unified",
            )

            self.moe_coordinator = coordinator
            logger.info(f"模型已保存到: {saved_path}")
            return True

        except Exception as e:
            logger.error(f"模型保存失败: {e!s}")
            return False
    def load_model(self, model_path: str, **kwargs: Any) -> bool:
        """加载已保存的模型"""
        _ = kwargs
        try:
            logger.info(f"加载模型: {model_path}")

            persistence = self.persistence or self._create_persistence()
            self.persistence = persistence

            loaded = persistence.load_moe_coordinator(model_path)
            if isinstance(loaded, tuple) and len(loaded) == 2:
                coordinator, _ = loaded
            else:
                coordinator = loaded

            self.moe_coordinator = coordinator
            if coordinator is not None:
                gating_network = getattr(coordinator, "gating_network", None)
                if isinstance(gating_network, GatingNetwork):
                    self.gating_network = gating_network

                experts = getattr(coordinator, "experts", None)
                if isinstance(experts, dict) and all(
                    isinstance(v, nn.Module) for v in experts.values()
                ):
                    self.expert_models = cast(dict[str, nn.Module], experts)

            return True

        except Exception as e:
            logger.error(f"模型加载失败: {e!s}")
            return False
