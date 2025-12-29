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

from strategies.ai_traders.unified_training_engine import TrainingResult, UnifiedTrainingEngine

from .expert_models import ExpertModelFactory
from .gating_network import GatingNetwork
from .moe_coordinator import MoECoordinator
from .moe_metrics_collector import MoEMetricsCollector
from .moe_model_persistence_extension import MoEModelPersistenceExtension
from .moe_training_data_pipeline import MoEDataPipeline
from .training_context import TrainingError, training_mode_context

logger = logging.getLogger(__name__)


from .moe_training_types import MoETrainingConfig, MoETrainingData, MoETrainingResult

class MoETrainingEngineTrainEpochMixin:
    def _setup_joint_optimizers(self) -> dict[str, torch.optim.Optimizer]:
        """设置联合训练优化器"""
        optimizers: dict[str, torch.optim.Optimizer] = {}

        # 专家优化器
        if hasattr(self, "expert_models") and self.expert_models:
            for name, expert in self.expert_models.items():
                optimizers[f"expert_{name}"] = torch.optim.Adam(
                    expert.parameters(),
                    lr=getattr(self.config, "learning_rate", 0.001),
                )

        # 门控优化器
        if hasattr(self, "gating_network") and self.gating_network:
            optimizers["gating"] = torch.optim.Adam(
                self.gating_network.parameters(),
                lr=getattr(self.config, "gating_learning_rate", self.config.learning_rate),
            )

        return optimizers

    def _train_joint_epoch(
        self,
        train_loader: DataLoader,
        optimizers: dict,
        epoch: int,
    ) -> dict[str, Any]:
        """执行一个联合训练轮次

        Args:
            train_loader: 训练数据加载器
            optimizers: 优化器字典
            epoch: 当前轮次

        Returns:
            dict: 训练指标

        """
        # 设置训练模式
        if hasattr(self, "gating_network") and self.gating_network:
            self.gating_network.train()

        for _expert_name, expert_model in self.expert_models.items():
            if expert_model:
                expert_model.train()

        epoch_metrics: dict[str, Any] = {
            "train_loss": 0.0,
            "train_accuracy": 0.0,
            "batch_count": 0,
            "gating_metrics": {},
            "expert_metrics": {},
            "joint_metrics": {},
        }

        for batch_idx, (features, targets) in enumerate(train_loader):
            # 清零梯度
            for optimizer in optimizers.values():
                optimizer.zero_grad()

            # 前向传播
            try:
                # 1. 门控网络预测
                if hasattr(self, "gating_network") and self.gating_network:
                    gating_outputs = self.gating_network(features)
                    expert_selections = torch.argmax(gating_outputs, dim=-1)
                else:
                    # 如果没有门控网络，随机选择专家
                    num_experts = len(self.expert_models)
                    expert_selections = torch.randint(0, num_experts, (features.size(0),))
                    gating_outputs = torch.randn(features.size(0), num_experts)

                # 2. 专家模型预测
                expert_outputs = {}
                for expert_name, expert_model in self.expert_models.items():
                    if expert_model:
                        expert_outputs[expert_name] = expert_model(features)
                    else:
                        expert_outputs[expert_name] = torch.randn(features.size(0), 1)

                # 3. 联合输出计算
                joint_outputs = self._compute_joint_outputs(expert_outputs, gating_outputs)

                # 4. 损失计算
                joint_loss = torch.nn.functional.mse_loss(joint_outputs.squeeze(), targets.float())

                # 5. 反向传播
                joint_loss.backward()

                # 6. 参数更新
                for optimizer in optimizers.values():
                    optimizer.step()

                # 7. 指标计算
                with torch.no_grad():
                    gating_metrics = self._compute_gating_metrics(gating_outputs, expert_selections)
                    expert_metrics = self._compute_expert_metrics(expert_outputs, targets)
                    joint_metrics = self._compute_joint_metrics(
                        joint_outputs,
                        targets,
                        gating_metrics,
                        expert_metrics,
                    )

                # 8. 累积指标
                epoch_metrics["train_loss"] += joint_loss.item()
                epoch_metrics["train_accuracy"] += joint_metrics.get("joint_accuracy", 0.0)
                epoch_metrics["batch_count"] += 1

                # 更新累积指标
                gating_accum = cast(dict[str, float], epoch_metrics["gating_metrics"])
                for key, value in gating_metrics.items():
                    if key not in gating_accum:
                        gating_accum[key] = 0.0
                    gating_accum[key] += float(value)

                # expert_metrics 是 TypedDict（含 list/int/float 混合值），这里仅累积 float 指标
                expert_accum = cast(dict[str, float], epoch_metrics["expert_metrics"])
                expert_accum["avg_expert_accuracy"] = float(
                    expert_accum.get("avg_expert_accuracy", 0.0)
                ) + float(
                    expert_metrics["avg_expert_accuracy"],
                )
                expert_accum["avg_expert_loss"] = float(
                    expert_accum.get("avg_expert_loss", 0.0)
                ) + float(
                    expert_metrics["avg_expert_loss"],
                )
                expert_accum["expert_diversity"] = float(
                    expert_accum.get("expert_diversity", 0.0)
                ) + float(
                    expert_metrics["expert_diversity"],
                )
                expert_accum["expert_performance_gap"] = float(
                    expert_accum.get("expert_performance_gap", 0.0),
                ) + float(expert_metrics["expert_performance_gap"])

                joint_accum = cast(dict[str, float], epoch_metrics["joint_metrics"])
                for key, value in joint_metrics.items():
                    if key not in joint_accum:
                        joint_accum[key] = 0.0
                    joint_accum[key] += float(value)

            except Exception as e:
                logger.error(f"训练批次{batch_idx}失败: {e}")
                continue

        # 计算平均指标
        if epoch_metrics["batch_count"] > 0:
            epoch_metrics["train_loss"] /= epoch_metrics["batch_count"]
            epoch_metrics["train_accuracy"] /= epoch_metrics["batch_count"]

            # 平均门控指标
            for key in epoch_metrics["gating_metrics"]:
                epoch_metrics["gating_metrics"][key] /= epoch_metrics["batch_count"]

            # 平均专家指标
            for key, value in epoch_metrics["expert_metrics"].items():
                if isinstance(value, dict):
                    for sub_key in value:
                        epoch_metrics["expert_metrics"][key][sub_key] = (
                            epoch_metrics["expert_metrics"][key][sub_key]
                            / epoch_metrics["batch_count"]
                        )
                else:
                    epoch_metrics["expert_metrics"][key] /= epoch_metrics["batch_count"]

            # 平均联合指标
            for key in epoch_metrics["joint_metrics"]:
                epoch_metrics["joint_metrics"][key] /= epoch_metrics["batch_count"]

        logger.info(
            f"Epoch {epoch} 训练完成 - Loss: {epoch_metrics['train_loss']:.4f}, "
            f"Accuracy: {epoch_metrics['train_accuracy']:.4f}"
        )

        return epoch_metrics

    def _compute_joint_outputs(
        self,
        expert_outputs: dict,
        gating_outputs: torch.Tensor,
    ) -> torch.Tensor:
        """计算联合输出"""
        try:
            gating_probs = torch.softmax(gating_outputs, dim=-1)

            # 将专家输出堆叠
            expert_tensors = []
            for expert_name in sorted(expert_outputs.keys()):
                expert_tensors.append(expert_outputs[expert_name].squeeze())

            if expert_tensors:
                expert_stack = torch.stack(expert_tensors, dim=-1)  # [batch_size, num_experts]
                joint_outputs = torch.sum(expert_stack * gating_probs, dim=-1)
            else:
                joint_outputs = torch.zeros(gating_outputs.size(0))

            return joint_outputs
        except Exception as e:
            logger.error(f"计算联合输出失败: {e}")
            return torch.zeros(gating_outputs.size(0))

    def _validate_joint_epoch(self, val_loader: DataLoader, epoch: int) -> dict[str, float]:
        """验证联合训练的一个epoch

        Args:
            val_loader: 验证数据加载器
            epoch: 当前epoch数

        Returns:
            Dict[str, float]: 验证指标字典

        """
        # 设置评估模式
        self.gating_network.eval()
        for expert in self.expert_models.values():
            expert.eval()

        # 初始化累积指标
        total_gating_metrics = {}
        total_expert_metrics = {}
        total_joint_metrics = {}
        total_loss = 0.0
        total_samples = 0

        # 存储预测结果用于额外指标计算
        all_predictions = []
        all_targets = []

        with torch.no_grad():
            for batch_idx, batch in enumerate(val_loader):
                try:
                    # 提取输入和目标 - batch 是 tuple (features, targets)
                    inputs, targets = batch
                    batch_size = inputs.size(0)

                    # 门控网络预测
                    gating_weights = self.gating_network(inputs)
                    expert_selections = torch.argmax(gating_weights, dim=-1)

                    # 专家模型预测
                    expert_outputs: dict[str, torch.Tensor] = {}
                    for expert_name, expert_model in self.expert_models.items():
                        expert_outputs[expert_name] = expert_model(inputs)

                    # 计算联合输出
                    joint_outputs = self._compute_joint_outputs(expert_outputs, gating_weights)

                    # 计算损失
                    joint_loss = self.criterion(joint_outputs, targets)
                    load_balancing_loss = self._compute_load_balancing_loss(gating_weights)
                    load_balance_weight = float(getattr(self.config, "load_balancing_weight", 0.01))
                    total_batch_loss = joint_loss + load_balance_weight * load_balancing_loss

                    # 累积损失
                    total_loss += total_batch_loss.item() * batch_size
                    total_samples += batch_size

                    # 计算各类指标
                    gating_metrics = self._compute_gating_metrics(gating_weights, expert_selections)
                    expert_metrics = self._compute_expert_metrics(expert_outputs, targets)
                    joint_metrics = self._compute_joint_metrics(
                        joint_outputs,
                        targets,
                        gating_metrics,
                        expert_metrics,
                    )

                    # 累积指标
                    for key, value in gating_metrics.items():
                        if key not in total_gating_metrics:
                            total_gating_metrics[key] = 0.0
                        total_gating_metrics[key] += value * batch_size

                    if "avg_expert_accuracy" not in total_expert_metrics:
                        total_expert_metrics["avg_expert_accuracy"] = 0.0
                    total_expert_metrics["avg_expert_accuracy"] += (
                        float(expert_metrics["avg_expert_accuracy"]) * batch_size
                    )

                    if "avg_expert_loss" not in total_expert_metrics:
                        total_expert_metrics["avg_expert_loss"] = 0.0
                    total_expert_metrics["avg_expert_loss"] += (
                        float(expert_metrics["avg_expert_loss"]) * batch_size
                    )

                    if "expert_diversity" not in total_expert_metrics:
                        total_expert_metrics["expert_diversity"] = 0.0
                    total_expert_metrics["expert_diversity"] += (
                        float(expert_metrics["expert_diversity"]) * batch_size
                    )

                    if "expert_performance_gap" not in total_expert_metrics:
                        total_expert_metrics["expert_performance_gap"] = 0.0
                    total_expert_metrics["expert_performance_gap"] += (
                        float(
                            expert_metrics["expert_performance_gap"],
                        )
                        * batch_size
                    )

                    for key, value in joint_metrics.items():
                        if key not in total_joint_metrics:
                            total_joint_metrics[key] = 0.0
                        total_joint_metrics[key] += value * batch_size

                    # 保存预测结果
                    all_predictions.append(joint_outputs.cpu())
                    all_targets.append(targets.cpu())

                except Exception as e:
                    logger.warning(f"验证批次 {batch_idx} 失败: {e!s}")
                    continue

        # 计算平均指标
        avg_metrics = {}

        # 平均损失
        avg_metrics["val_loss"] = total_loss / total_samples if total_samples > 0 else 0.0

        # 平均门控指标
        for key, value in total_gating_metrics.items():
            avg_metrics[f"val_gating_{key}"] = value / total_samples if total_samples > 0 else 0.0

        # 平均专家指标
        for key, value in total_expert_metrics.items():
            avg_metrics[f"val_expert_{key}"] = value / total_samples if total_samples > 0 else 0.0

        # 平均联合指标
        for key, value in total_joint_metrics.items():
            avg_metrics[f"val_joint_{key}"] = value / total_samples if total_samples > 0 else 0.0

        # 计算额外验证指标
        if all_predictions and all_targets:
            try:
                pred_tensor = torch.cat(all_predictions, dim=0)
                target_tensor = torch.cat(all_targets, dim=0)

                # 相关系数
                if pred_tensor.numel() > 1 and target_tensor.numel() > 1:
                    correlation = torch.corrcoef(
                        torch.stack(
                            [
                                pred_tensor.flatten(),
                                target_tensor.flatten(),
                            ]
                        )
                    )[0, 1]
                    if not torch.isnan(correlation):
                        avg_metrics["val_correlation"] = correlation.item()

                # MAE和RMSE
                mae = torch.mean(torch.abs(pred_tensor - target_tensor))
                rmse = torch.sqrt(torch.mean((pred_tensor - target_tensor) ** 2))
                avg_metrics["val_mae"] = mae.item()
                avg_metrics["val_rmse"] = rmse.item()

            except Exception as e:
                logger.warning(f"计算额外验证指标失败: {e!s}")

        logger.info(
            f"Epoch {epoch} 验证完成，平均损失: {avg_metrics.get('val_loss', 0.0):.4f}",
        )

        return avg_metrics

    def _is_best_model(self, metrics: dict[str, float]) -> bool:
        """判断是否为最佳模型"""
        if not self.best_metrics:
            self.best_metrics = metrics
            return True

        current_loss = metrics.get("val_loss", float("inf"))
        best_loss = self.best_metrics.get("val_loss", float("inf"))

        if current_loss < best_loss:
            self.best_metrics = metrics
            return True

        return False

    def _save_best_models(self):
        """保存最佳模型 - 使用统一持久化系统"""
        try:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            base_model_id = (
                f"{self.trader_id}_best_{timestamp}" if self.trader_id else f"best_{timestamp}"
            )

            # 保存专家模型
            if hasattr(self, "expert_models") and self.expert_models:
                for expert_name, expert_model in self.expert_models.items():
                    if expert_model and hasattr(expert_model, "state_dict"):
                        try:
                            model_id = f"{base_model_id}_{expert_name}"
                            persistence = self.persistence or self._create_persistence()
                            self.persistence = persistence
                            path = persistence.save_expert_model(
                                expert=expert_model,
                                expert_id=expert_name,
                                model_id=model_id,
                                trainer_id=self.trader_id or "moe_trainer",
                                training_config=self.config.__dict__
                                if hasattr(self.config, "__dict__")
                                else {},
                                training_metrics=self.best_metrics,
                                is_production=False,  # 标记为最佳模型但非生产
                            )
                            logger.info(f"保存最佳专家模型 {expert_name}: {path}")
                        except Exception as e:
                            logger.error(f"保存专家模型 {expert_name} 失败: {e}")

            # 保存门控网络
            if hasattr(self, "gating_network") and self.gating_network:
                if hasattr(self.gating_network, "state_dict"):
                    try:
                        model_id = f"{base_model_id}_gating"
                        persistence = self.persistence or self._create_persistence()
                        self.persistence = persistence
                        path = persistence.save_gating_network(
                            gating_network=self.gating_network,
                            model_id=model_id,
                            trainer_id=self.trader_id or "moe_trainer",
                            training_config=self.config.__dict__
                            if hasattr(self.config, "__dict__")
                            else {},
                            training_metrics=self.best_metrics,
                            validation_metrics=self.best_metrics,
                        )
                        logger.info(f"保存最佳门控网络: {path}")
                    except Exception as e:
                        logger.error(f"保存门控网络失败: {e}")

            # 保存训练配置和指标（作为元数据）
            try:
                config_dict = {}
                if hasattr(self.config, "__dict__"):
                    config_dict = self.config.__dict__.copy()
                elif hasattr(self.config, "_asdict"):
                    config_dict = self.config._asdict()
                else:
                    config_dict = {"config_type": str(type(self.config))}

                config_dict["best_metrics"] = self.best_metrics
                config_dict["training_history"] = self.moe_training_history[
                    -10:
                ]  # 只保存最近10个epoch

                # 保存配置文件作为备份
                save_dir = Path(getattr(self.config, "model_save_path", "models/moe"))
                save_dir.mkdir(parents=True, exist_ok=True)
                config_path = save_dir / f"config_{timestamp}.json"
                with open(config_path, "w", encoding="utf-8") as f:
                    json.dump(config_dict, f, indent=2, ensure_ascii=False, default=str)
                logger.info(f"训练配置已保存: {config_path}")

            except Exception as e:
                logger.error(f"保存训练配置失败: {e}")

            logger.info("最佳模型保存完成（使用统一持久化系统）")

        except Exception as e:
            logger.error(f"保存最佳模型失败: {e!s}")

    def _merge_staged_results(
        self,
        expert_result: MoETrainingResult,
        gating_result: MoETrainingResult,
    ) -> MoETrainingResult:
        """合并分阶段训练结果"""
        merged_metrics = {**expert_result.metrics, **gating_result.metrics}
        merged_paths = {**expert_result.model_paths, **gating_result.model_paths}

        return MoETrainingResult(
            success=True,
            metrics=merged_metrics,
            model_paths=merged_paths,
        )

    def _setup_learning_rate_schedulers(
        self, optimizers: dict
    ) -> dict[
        str, torch.optim.lr_scheduler.LRScheduler | torch.optim.lr_scheduler.ReduceLROnPlateau
    ]:
        """设置学习率调度器

        Args:
            optimizers: 优化器字典 {'gating': optimizer, 'expert_0': optimizer, ...}

        Returns:
            dict: 调度器字典

        """
        try:
            schedulers: dict[
                str,
                torch.optim.lr_scheduler.LRScheduler | torch.optim.lr_scheduler.ReduceLROnPlateau,
            ] = {}

            # 获取调度器配置
            lr_config = getattr(self.config, "learning_rate_schedule", {})

            for name, optimizer in optimizers.items():
                if name == "gating":
                    # 门控网络调度器配置
                    gating_config = lr_config.get("gating", {})
                    scheduler_type = gating_config.get("type", "step")

                    if scheduler_type == "step":
                        schedulers[name] = torch.optim.lr_scheduler.StepLR(
                            optimizer,
                            step_size=gating_config.get("step_size", 10),
                            gamma=gating_config.get("decay", 0.95),
                        )
                    elif scheduler_type == "cosine":
                        schedulers[name] = torch.optim.lr_scheduler.CosineAnnealingLR(
                            optimizer,
                            T_max=gating_config.get("T_max", 50),
                            eta_min=gating_config.get("eta_min", 1e-6),
                        )
                    elif scheduler_type == "exponential":
                        schedulers[name] = torch.optim.lr_scheduler.ExponentialLR(
                            optimizer,
                            gamma=gating_config.get("decay", 0.95),
                        )
                    else:
                        # 默认使用StepLR
                        schedulers[name] = torch.optim.lr_scheduler.StepLR(
                            optimizer,
                            step_size=10,
                            gamma=0.95,
                        )

                elif name.startswith("expert"):
                    # 专家网络调度器配置
                    expert_config = lr_config.get("expert", {})
                    scheduler_type = expert_config.get("type", "step")

                    if scheduler_type == "step":
                        schedulers[name] = torch.optim.lr_scheduler.StepLR(
                            optimizer,
                            step_size=expert_config.get("step_size", 15),
                            gamma=expert_config.get("decay", 0.9),
                        )
                    elif scheduler_type == "cosine":
                        schedulers[name] = torch.optim.lr_scheduler.CosineAnnealingLR(
                            optimizer,
                            T_max=expert_config.get("T_max", 100),
                            eta_min=expert_config.get("eta_min", 1e-6),
                        )
                    elif scheduler_type == "exponential":
                        schedulers[name] = torch.optim.lr_scheduler.ExponentialLR(
                            optimizer,
                            gamma=expert_config.get("decay", 0.9),
                        )
                    elif scheduler_type == "plateau":
                        schedulers[name] = torch.optim.lr_scheduler.ReduceLROnPlateau(
                            optimizer,
                            mode="min",
                            factor=expert_config.get("factor", 0.5),
                            patience=expert_config.get("patience", 5),
                            min_lr=expert_config.get("min_lr", 1e-6),
                        )
                    else:
                        # 默认使用StepLR
                        schedulers[name] = torch.optim.lr_scheduler.StepLR(
                            optimizer,
                            step_size=15,
                            gamma=0.9,
                        )
                else:
                    # 其他优化器使用默认调度器
                    schedulers[name] = torch.optim.lr_scheduler.StepLR(
                        optimizer,
                        step_size=20,
                        gamma=0.95,
                    )

            # 记录调度器设置
            scheduler_info = {
                name: type(scheduler).__name__ for name, scheduler in schedulers.items()
            }
            logger.info(f"学习率调度器设置完成: {scheduler_info}")

            return schedulers

        except Exception as e:
            logger.error(f"设置学习率调度器失败: {e!s}")
            # 返回空字典，训练将继续但没有学习率调度
            return {}
