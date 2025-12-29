"""
文件路径：strategies/moe/moe_training_engine_train_mixin.py
文件名：moe_training_engine_train_mixin.py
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

class MoETrainingEngineTrainMetricsMixin:
    def _compute_gating_metrics(
        self,
        gating_probs: torch.Tensor,
        targets: torch.Tensor,
    ) -> dict[str, float]:
        """计算门控网络性能指标

        Args:
            gating_probs: 门控网络输出概率 [batch_size, num_experts]
            targets: 目标标签 [batch_size]

        Returns:
            dict: 门控网络指标

        """
        try:
            metrics = {}

            # 1. 专家使用分布均匀性（熵）
            expert_usage = torch.mean(gating_probs, dim=0)  # [num_experts]
            gating_entropy = -torch.sum(expert_usage * torch.log(expert_usage + 1e-8))
            metrics["gating_entropy"] = gating_entropy.item()

            # 2. 负载均衡指标
            num_experts = gating_probs.size(-1)
            ideal_usage = 1.0 / num_experts
            load_balance_loss = torch.sum((expert_usage - ideal_usage) ** 2)
            metrics["load_balance_loss"] = load_balance_loss.item()

            # 3. 专家选择置信度
            max_probs, _ = torch.max(gating_probs, dim=-1)
            avg_confidence = torch.mean(max_probs)
            metrics["avg_confidence"] = avg_confidence.item()

            # 4. 专家激活稀疏性
            active_experts = torch.sum(gating_probs > 0.1, dim=-1).float()
            avg_active_experts = torch.mean(active_experts)
            metrics["avg_active_experts"] = avg_active_experts.item()

            # 5. 门控网络稳定性（方差）
            gating_variance = torch.var(gating_probs, dim=0)
            avg_variance = torch.mean(gating_variance)
            metrics["gating_variance"] = avg_variance.item()

            logger.debug(
                f"门控指标: 熵={metrics['gating_entropy']:.4f}, "
                f"负载均衡={metrics['load_balance_loss']:.4f}, "
                f"置信度={metrics['avg_confidence']:.4f}"
            )

            return metrics

        except Exception as e:
            logger.error(f"计算门控指标失败: {e!s}")
            return {
                "gating_entropy": 0.0,
                "load_balance_loss": 0.0,
                "avg_confidence": 0.0,
                "avg_active_experts": 0.0,
                "gating_variance": 0.0,
            }

    def _compute_expert_metrics(
        self,
        expert_outputs: dict,
        targets: torch.Tensor,
    ) -> _ExpertMetrics:
        """计算专家模型性能指标

        Args:
            expert_outputs: 专家输出字典 {expert_name: tensor}
            targets: 目标标签 [batch_size]

        Returns:
            dict: 专家模型指标

        """
        try:
            metrics: _ExpertMetrics = {
                "expert_accuracies": [],
                "expert_losses": [],
                "avg_expert_accuracy": 0.0,
                "avg_expert_loss": 0.0,
                "expert_diversity": 0.0,
                "expert_utilization": [],
                "best_expert_idx": 0,
                "worst_expert_idx": 0,
                "expert_performance_gap": 0.0,
            }

            # 处理专家输出格式
            if isinstance(expert_outputs, dict):
                expert_names = sorted(expert_outputs.keys())
                num_experts = len(expert_names)

                # 1. 各专家独立准确率
                expert_accuracies = []
                expert_losses = []

                for expert_name in expert_names:
                    expert_output = expert_outputs[expert_name]  # [batch_size, output_dim]

                    # 确保输出维度正确
                    if expert_output.dim() == 1:
                        expert_output = expert_output.unsqueeze(-1)

                    # 计算损失（根据任务类型）
                    if targets.dtype == torch.float32:
                        # 回归任务
                        expert_loss = F.mse_loss(expert_output.squeeze(), targets)
                        # 计算准确率（回归任务使用相对误差）
                        relative_error = torch.abs(expert_output.squeeze() - targets) / (
                            torch.abs(targets) + 1e-8
                        )
                        accuracy = (relative_error < 0.1).float().mean()  # 10%误差内认为正确
                    else:
                        # 分类任务
                        expert_loss = F.cross_entropy(expert_output, targets)
                        predictions = torch.argmax(expert_output, dim=1)
                        accuracy = (predictions == targets).float().mean()

                    expert_losses.append(expert_loss.item())
                    expert_accuracies.append(accuracy.item())

                metrics["expert_accuracies"] = expert_accuracies
                metrics["expert_losses"] = expert_losses
                metrics["avg_expert_accuracy"] = (
                    sum(expert_accuracies) / len(expert_accuracies) if expert_accuracies else 0.0
                )
                metrics["avg_expert_loss"] = (
                    sum(expert_losses) / len(expert_losses) if expert_losses else 0.0
                )

                # 2. 专家多样性指标
                expert_diversity = 0.0
                if num_experts > 1:
                    expert_tensors = [expert_outputs[name].squeeze() for name in expert_names]

                    for i in range(num_experts):
                        for j in range(i + 1, num_experts):
                            # 计算专家i和j的输出相似性
                            output_i = expert_tensors[i]
                            output_j = expert_tensors[j]

                            # 使用余弦相似度
                            similarity = F.cosine_similarity(
                                output_i.flatten(),
                                output_j.flatten(),
                                dim=0,
                            )
                            expert_diversity += float((1.0 - similarity.abs()).item())

                    num_pairs = num_experts * (num_experts - 1) / 2
                    expert_diversity = expert_diversity / num_pairs

                metrics["expert_diversity"] = expert_diversity

                # 3. 专家利用率（暂时设为均匀分布）
                metrics["expert_utilization"] = (
                    [1.0 / num_experts] * num_experts if num_experts > 0 else []
                )

                # 4. 最佳专家识别
                if expert_accuracies:
                    best_expert_idx = expert_accuracies.index(max(expert_accuracies))
                    worst_expert_idx = expert_accuracies.index(min(expert_accuracies))
                    metrics["best_expert_idx"] = best_expert_idx
                    metrics["worst_expert_idx"] = worst_expert_idx
                    metrics["expert_performance_gap"] = max(expert_accuracies) - min(
                        expert_accuracies
                    )
                else:
                    metrics["best_expert_idx"] = 0
                    metrics["worst_expert_idx"] = 0
                    metrics["expert_performance_gap"] = 0.0

            else:
                # 如果expert_outputs不是字典格式，返回默认值（已在 metrics 初始化）
                pass

            logger.debug(
                f"专家指标: 平均准确率={metrics['avg_expert_accuracy']:.4f}, "
                f"多样性={metrics['expert_diversity']:.4f}, "
                f"性能差距={metrics['expert_performance_gap']:.4f}"
            )

            return metrics

        except Exception as e:
            logger.error(f"计算专家指标失败: {e!s}")
            return {
                "expert_accuracies": [],
                "expert_losses": [],
                "avg_expert_accuracy": 0.0,
                "avg_expert_loss": 0.0,
                "expert_diversity": 0.0,
                "expert_utilization": [],
                "best_expert_idx": 0,
                "worst_expert_idx": 0,
                "expert_performance_gap": 0.0,
            }

    def _compute_joint_metrics(
        self,
        joint_outputs: torch.Tensor,
        targets: torch.Tensor,
        gating_metrics: Mapping[str, Any],
        expert_metrics: Mapping[str, Any],
    ) -> dict[str, float]:
        """计算联合训练性能指标

        Args:
            joint_outputs: MoE模型最终输出 [batch_size]
            targets: 目标标签 [batch_size]
            gating_metrics: 门控网络指标
            expert_metrics: 专家模型指标

        Returns:
            dict: 联合训练指标

        """
        try:
            metrics = {}

            # 1. MoE整体性能
            if targets.dtype == torch.float32:
                # 回归任务
                moe_loss = F.mse_loss(joint_outputs, targets)
                # 计算准确率（回归任务使用相对误差）
                relative_error = torch.abs(joint_outputs - targets) / (torch.abs(targets) + 1e-8)
                moe_accuracy = (relative_error < 0.1).float().mean()  # 10%误差内认为正确
            else:
                # 分类任务
                if joint_outputs.dim() == 1:
                    joint_outputs = joint_outputs.unsqueeze(-1)
                moe_loss = F.cross_entropy(joint_outputs, targets)
                moe_predictions = torch.argmax(joint_outputs, dim=1)
                moe_accuracy = (moe_predictions == targets).float().mean()

            metrics["moe_loss"] = moe_loss.item()
            metrics["moe_accuracy"] = moe_accuracy.item()
            metrics["joint_accuracy"] = moe_accuracy.item()  # 为训练循环提供

            # 2. MoE vs 最佳单专家性能对比
            best_single_expert_acc = expert_metrics.get("avg_expert_accuracy", 0.0)
            if expert_metrics.get("expert_accuracies"):
                best_single_expert_acc = max(expert_metrics["expert_accuracies"])

            metrics["best_single_expert_accuracy"] = best_single_expert_acc
            metrics["moe_improvement"] = moe_accuracy.item() - best_single_expert_acc

            # 3. 集成效果评估
            # 使用专家平均准确率作为基线
            avg_ensemble_accuracy = expert_metrics.get("avg_expert_accuracy", 0.0)
            metrics["avg_ensemble_accuracy"] = avg_ensemble_accuracy
            metrics["gating_vs_avg_improvement"] = moe_accuracy.item() - avg_ensemble_accuracy

            # 4. 门控质量评估
            # 使用门控置信度作为最优性指标
            gating_optimality = gating_metrics.get("avg_confidence", 0.0)
            metrics["gating_optimality"] = gating_optimality

            # 5. 训练稳定性指标
            # 计算损失的标准差作为稳定性指标
            if joint_outputs.numel() > 1:
                if targets.dtype == torch.float32:
                    batch_losses = F.mse_loss(joint_outputs, targets, reduction="none")
                else:
                    if joint_outputs.dim() == 1:
                        joint_outputs = joint_outputs.unsqueeze(-1)
                    batch_losses = F.cross_entropy(joint_outputs, targets, reduction="none")

                loss_std = torch.std(batch_losses)
                metrics["loss_stability"] = loss_std.item()
            else:
                metrics["loss_stability"] = 0.0

            logger.debug(
                f"联合指标: MoE准确率={metrics['moe_accuracy']:.4f}, "
                f"改进幅度={metrics['moe_improvement']:.4f}, "
                f"门控最优性={metrics['gating_optimality']:.4f}"
            )

            return metrics

        except Exception as e:
            logger.error(f"计算联合指标失败: {e!s}")
            return {
                "moe_loss": 0.0,
                "moe_accuracy": 0.0,
                "joint_accuracy": 0.0,
                "best_single_expert_accuracy": 0.0,
                "moe_improvement": 0.0,
                "avg_ensemble_accuracy": 0.0,
                "gating_vs_avg_improvement": 0.0,
                "gating_optimality": 0.0,
                "loss_stability": 0.0,
            }
