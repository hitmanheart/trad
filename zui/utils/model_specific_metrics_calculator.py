"""模型特定指标计算器

专门用于计算机器学习模型相关的性能指标，包括：
- 预测准确率分析
- 特征重要性排序
- 过拟合检测指标
- 模型置信度分布
"""

import logging
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score

logger = logging.getLogger(__name__)


class ModelSpecificMetricsCalculator:
    """模型特定指标计算器"""

    def __init__(
        self,
        model_predictions: pd.DataFrame | None = None,
        actual_returns: pd.DataFrame | None = None,
        feature_importance: dict[str, float] | None = None,
        training_history: list[dict[str, Any]] | None = None,
        model_confidence: pd.DataFrame | None = None,
    ):
        """初始化模型特定指标计算器
        
        Args:
            model_predictions: 模型预测结果 (包含预测值、实际值、时间戳等)
            actual_returns: 实际收益率数据
            feature_importance: 特征重要性字典 {feature_name: importance_score}
            training_history: 训练历史记录 (包含loss、accuracy等训练指标)
            model_confidence: 模型置信度数据 (包含预测置信度分数)

        """
        self.model_predictions = (
            model_predictions if model_predictions is not None else pd.DataFrame()
        )
        self.actual_returns = (
            actual_returns if actual_returns is not None else pd.DataFrame()
        )
        self.feature_importance = (
            feature_importance if feature_importance is not None else {}
        )
        self.training_history = (
            training_history if training_history is not None else []
        )
        self.model_confidence = (
            model_confidence if model_confidence is not None else pd.DataFrame()
        )

        # 预处理数据
        self._preprocess_data()

    def _preprocess_data(self):
        """预处理输入数据"""
        try:
            # 确保预测数据包含必要的列
            if not self.model_predictions.empty:
                required_columns = ["predicted", "actual", "timestamp"]
                missing_columns = [
                    col for col in required_columns
                    if col not in self.model_predictions.columns
                ]
                if missing_columns:
                    logger.warning(f"模型预测数据缺少列: {missing_columns}")

                # 转换时间戳
                if "timestamp" in self.model_predictions.columns:
                    self.model_predictions["timestamp"] = pd.to_datetime(
                        self.model_predictions["timestamp"],
                    )

            # 确保置信度数据格式正确
            if not self.model_confidence.empty:
                if "confidence_score" not in self.model_confidence.columns:
                    logger.warning("模型置信度数据缺少confidence_score列")

                if "timestamp" in self.model_confidence.columns:
                    self.model_confidence = self.model_confidence.copy()
                    self.model_confidence["timestamp"] = pd.to_datetime(
                        self.model_confidence["timestamp"],
                    )

        except Exception as e:
            logger.error(f"数据预处理失败: {e}")

    def calculate_prediction_accuracy(self) -> dict[str, float]:
        """计算预测准确率指标
        
        Returns:
            包含各种准确率指标的字典

        """
        if self.model_predictions.empty:
            return {
                "direction_accuracy": 0.0,
                "magnitude_accuracy": 0.0,
                "precision": 0.0,
                "recall": 0.0,
                "f1_score": 0.0,
                "mape": 0.0,  # Mean Absolute Percentage Error
                "rmse": 0.0,   # Root Mean Square Error
            }

        try:
            predicted = self.model_predictions["predicted"].values
            actual = self.model_predictions["actual"].values

            # 方向准确率（预测涨跌方向的准确性）
            predicted_direction = np.sign(predicted)
            actual_direction = np.sign(actual)
            direction_accuracy = accuracy_score(actual_direction, predicted_direction)

            # 幅度准确率（预测值与实际值的接近程度）
            magnitude_errors = np.abs(predicted - actual) / (np.abs(actual) + 1e-8)
            magnitude_accuracy = 1.0 - np.mean(magnitude_errors)
            magnitude_accuracy = max(0.0, magnitude_accuracy)  # 确保非负

            # 分类指标（将连续值转换为涨跌分类）
            predicted_binary = (predicted > 0).astype(int)
            actual_binary = (actual > 0).astype(int)

            precision = precision_score(actual_binary, predicted_binary, zero_division=0)
            recall = recall_score(actual_binary, predicted_binary, zero_division=0)
            f1 = f1_score(actual_binary, predicted_binary, zero_division=0)

            # MAPE (Mean Absolute Percentage Error)
            mape = np.mean(np.abs((actual - predicted) / (actual + 1e-8))) * 100

            # RMSE (Root Mean Square Error)
            rmse = np.sqrt(np.mean((actual - predicted) ** 2))

            return {
                "direction_accuracy": float(direction_accuracy),
                "magnitude_accuracy": float(magnitude_accuracy),
                "precision": float(precision),
                "recall": float(recall),
                "f1_score": float(f1),
                "mape": float(mape),
                "rmse": float(rmse),
            }

        except Exception as e:
            logger.error(f"预测准确率计算失败: {e}")
            return {
                "direction_accuracy": 0.0,
                "magnitude_accuracy": 0.0,
                "precision": 0.0,
                "recall": 0.0,
                "f1_score": 0.0,
                "mape": 0.0,
                "rmse": 0.0,
            }

    def calculate_feature_importance_ranking(self) -> dict[str, Any]:
        """计算特征重要性排序
        
        Returns:
            特征重要性分析结果

        """
        if not self.feature_importance:
            return {
                "top_features": [],
                "importance_distribution": {},
                "feature_count": 0,
                "importance_concentration": 0.0,
            }

        try:
            # 按重要性排序
            sorted_features = sorted(
                self.feature_importance.items(),
                key=lambda x: x[1],
                reverse=True,
            )

            # 获取前10个最重要的特征
            top_features = sorted_features[:10]

            # 计算重要性分布
            importance_values = list(self.feature_importance.values())
            total_importance = sum(importance_values)

            importance_distribution = {
                "mean": float(np.mean(importance_values)),
                "std": float(np.std(importance_values)),
                "min": float(np.min(importance_values)),
                "max": float(np.max(importance_values)),
                "median": float(np.median(importance_values)),
            }

            # 计算重要性集中度（前20%特征的重要性占比）
            top_20_percent_count = max(1, len(sorted_features) // 5)
            top_20_percent_importance = sum([
                imp for _, imp in sorted_features[:top_20_percent_count]
            ])
            importance_concentration = (
                top_20_percent_importance / total_importance
                if total_importance > 0 else 0.0
            )

            return {
                "top_features": [
                    {"name": name, "importance": float(imp)}
                    for name, imp in top_features
                ],
                "importance_distribution": importance_distribution,
                "feature_count": len(self.feature_importance),
                "importance_concentration": importance_concentration,
            }

        except Exception as e:
            logger.error(f"特征重要性排序计算失败: {e}")
            return {
                "top_features": [],
                "importance_distribution": {},
                "feature_count": 0,
                "importance_concentration": 0.0,
            }

    def calculate_moe_feature_importance_ranking(
        self,
        moe_coordinator: Any,
    ) -> dict[str, Any]:
        """计算MoE特征重要性排序
        
        Args:
            moe_coordinator: MoE协调器实例
            
        Returns:
            MoE特征重要性分析结果

        """
        try:
            # 获取门控网络特征重要性
            gating_importance = {}
            if (hasattr(moe_coordinator, "gating_network") and
                hasattr(moe_coordinator.gating_network, "get_feature_importance")):
                gating_importance = moe_coordinator.gating_network.get_feature_importance()

            # 获取各专家特征重要性
            expert_importance = {}
            if hasattr(moe_coordinator, "experts"):
                for expert_name, expert in moe_coordinator.experts.items():
                    if hasattr(expert, "get_feature_importance"):
                        expert_importance[expert_name] = expert.get_feature_importance()

            # 计算门控网络特征排序
            gating_ranking = self._rank_features(gating_importance)

            # 计算各专家特征排序
            expert_rankings = {}
            for expert_name, importance in expert_importance.items():
                expert_rankings[expert_name] = self._rank_features(importance)

            # 计算综合特征重要性（加权平均）
            combined_importance = self._combine_feature_importance(
                gating_importance, expert_importance,
            )
            combined_ranking = self._rank_features(combined_importance)

            return {
                "gating_network": {
                    "importance": gating_importance,
                    "ranking": gating_ranking,
                },
                "experts": {
                    expert_name: {
                        "importance": importance,
                        "ranking": expert_rankings.get(expert_name, []),
                    }
                    for expert_name, importance in expert_importance.items()
                },
                "combined": {
                    "importance": combined_importance,
                    "ranking": combined_ranking,
                },
                "summary": {
                    "total_features": len(combined_importance),
                    "gating_features": len(gating_importance),
                    "expert_count": len(expert_importance),
                },
            }

        except Exception as e:
            logger.error(f"MoE特征重要性排序计算失败: {e}")
            return {
                "gating_network": {"importance": {}, "ranking": []},
                "experts": {},
                "combined": {"importance": {}, "ranking": []},
                "summary": {"total_features": 0, "gating_features": 0, "expert_count": 0},
            }

    def _rank_features(self, importance_dict: dict[str, float]) -> list[dict[str, Any]]:
        """对特征重要性进行排序
        
        Args:
            importance_dict: 特征重要性字典
            
        Returns:
            排序后的特征列表

        """
        if not importance_dict:
            return []

        sorted_features = sorted(
            importance_dict.items(),
            key=lambda x: x[1],
            reverse=True,
        )

        return [
            {
                "name": name,
                "importance": float(importance),
                "rank": rank + 1,
            }
            for rank, (name, importance) in enumerate(sorted_features[:20])  # 只返回前20个
        ]

    def _combine_feature_importance(
        self,
        gating_importance: dict[str, float],
        expert_importance: dict[str, dict[str, float]],
    ) -> dict[str, float]:
        """合并门控网络和专家的特征重要性
        
        Args:
            gating_importance: 门控网络特征重要性
            expert_importance: 各专家特征重要性
            
        Returns:
            合并后的特征重要性

        """
        combined = {}

        # 添加门控网络特征重要性（权重0.3）
        for feature, importance in gating_importance.items():
            combined[feature] = combined.get(feature, 0.0) + importance * 0.3

        # 添加专家特征重要性（权重0.7，平均分配给各专家）
        if expert_importance:
            expert_weight = 0.7 / len(expert_importance)
            for _expert_name, importance_dict in expert_importance.items():
                for feature, importance in importance_dict.items():
                    combined[feature] = combined.get(feature, 0.0) + importance * expert_weight

        return combined

    def calculate_overfitting_detection(self) -> dict[str, Any]:
        """计算过拟合检测指标
        
        Returns:
            过拟合检测结果

        """
        if not self.training_history:
            return {
                "overfitting_score": 0.0,
                "training_validation_gap": 0.0,
                "early_stopping_epoch": 0,
                "convergence_stability": 0.0,
                "overfitting_risk": "unknown",
            }

        try:
            # 提取训练和验证指标
            train_losses = []
            val_losses = []
            train_accuracies = []
            val_accuracies = []

            for epoch_data in self.training_history:
                if "train_loss" in epoch_data:
                    train_losses.append(epoch_data["train_loss"])
                if "val_loss" in epoch_data:
                    val_losses.append(epoch_data["val_loss"])
                if "train_accuracy" in epoch_data:
                    train_accuracies.append(epoch_data["train_accuracy"])
                if "val_accuracy" in epoch_data:
                    val_accuracies.append(epoch_data["val_accuracy"])

            # 计算过拟合评分
            overfitting_score = 0.0
            training_validation_gap = 0.0

            if train_losses and val_losses:
                # 基于损失函数的过拟合检测
                min_length = min(len(train_losses), len(val_losses))
                train_losses = train_losses[:min_length]
                val_losses = val_losses[:min_length]

                # 计算训练和验证损失的差距
                loss_gaps = [
                    val - train
                    for train, val in zip(train_losses, val_losses, strict=False)
                ]
                training_validation_gap = float(
                    np.mean(loss_gaps[-5:]) if len(loss_gaps) >= 5 else np.mean(loss_gaps),
                )

                # 检测验证损失是否开始上升（过拟合信号）
                if len(val_losses) >= 10:
                    recent_trend = np.polyfit(range(len(val_losses[-10:])), val_losses[-10:], 1)[0]
                    if recent_trend > 0:  # 验证损失上升
                        overfitting_score += 0.5

                # 检测训练验证差距是否过大
                if training_validation_gap > 0.1:
                    overfitting_score += 0.3

            # 基于准确率的过拟合检测
            if train_accuracies and val_accuracies:
                min_length = min(len(train_accuracies), len(val_accuracies))
                train_accuracies = train_accuracies[:min_length]
                val_accuracies = val_accuracies[:min_length]

                accuracy_gaps = [
                    train - val
                    for train, val in zip(train_accuracies, val_accuracies, strict=False)
                ]
                avg_accuracy_gap = float(
                    np.mean(accuracy_gaps[-5:])
                    if len(accuracy_gaps) >= 5
                    else np.mean(accuracy_gaps),
                )

                if avg_accuracy_gap > 0.1:  # 训练准确率显著高于验证准确率
                    overfitting_score += 0.2

            # 寻找最佳停止点（早停）
            early_stopping_epoch = len(self.training_history)
            if val_losses:
                min_val_loss_epoch = np.argmin(val_losses) + 1
                early_stopping_epoch = min_val_loss_epoch

            # 计算收敛稳定性
            convergence_stability = 0.0
            if train_losses and len(train_losses) >= 10:
                recent_losses = train_losses[-10:]
                stability = 1.0 - (np.std(recent_losses) / (np.mean(recent_losses) + 1e-8))
                convergence_stability = max(0.0, float(stability))

            # 确定过拟合风险等级
            if overfitting_score >= 0.7:
                overfitting_risk = "high"
            elif overfitting_score >= 0.4:
                overfitting_risk = "medium"
            elif overfitting_score >= 0.2:
                overfitting_risk = "low"
            else:
                overfitting_risk = "minimal"

            return {
                "overfitting_score": float(overfitting_score),
                "training_validation_gap": float(training_validation_gap),
                "early_stopping_epoch": int(early_stopping_epoch),
                "convergence_stability": float(convergence_stability),
                "overfitting_risk": overfitting_risk,
            }

        except Exception as e:
            logger.error(f"过拟合检测计算失败: {e}")
            return {
                "overfitting_score": 0.0,
                "training_validation_gap": 0.0,
                "early_stopping_epoch": 0,
                "convergence_stability": 0.0,
                "overfitting_risk": "unknown",
            }

    def calculate_model_confidence_distribution(self) -> dict[str, Any]:
        """计算模型置信度分布
        
        Returns:
            模型置信度分析结果

        """
        if self.model_confidence.empty or "confidence_score" not in self.model_confidence.columns:
            return {
                "confidence_stats": {},
                "confidence_distribution": {},
                "high_confidence_ratio": 0.0,
                "confidence_trend": "stable",
                "calibration_score": 0.0,
            }

        try:
            confidence_scores = self.model_confidence["confidence_score"].values

            # 基础统计信息
            confidence_stats = {
                "mean": float(np.mean(confidence_scores)),
                "std": float(np.std(confidence_scores)),
                "min": float(np.min(confidence_scores)),
                "max": float(np.max(confidence_scores)),
                "median": float(np.median(confidence_scores)),
                "q25": float(np.percentile(confidence_scores, 25)),
                "q75": float(np.percentile(confidence_scores, 75)),
            }

            # 置信度分布
            confidence_distribution = {
                "very_high": float(np.sum(confidence_scores >= 0.9) / len(confidence_scores)),
                "high": float(
                    np.sum((confidence_scores >= 0.7) & (confidence_scores < 0.9))
                    / len(confidence_scores),
                ),
                "medium": float(
                    np.sum((confidence_scores >= 0.5) & (confidence_scores < 0.7))
                    / len(confidence_scores),
                ),
                "low": float(
                    np.sum((confidence_scores >= 0.3) & (confidence_scores < 0.5))
                    / len(confidence_scores),
                ),
                "very_low": float(np.sum(confidence_scores < 0.3) / len(confidence_scores)),
            }

            # 高置信度比例
            high_confidence_ratio = float(np.sum(confidence_scores >= 0.7) / len(confidence_scores))

            # 置信度趋势分析
            confidence_trend = "stable"
            if len(confidence_scores) >= 20:
                # 计算最近趋势
                recent_scores = confidence_scores[-20:]
                early_scores = confidence_scores[:20]

                recent_mean = np.mean(recent_scores)
                early_mean = np.mean(early_scores)

                if recent_mean > early_mean + 0.05:
                    confidence_trend = "improving"
                elif recent_mean < early_mean - 0.05:
                    confidence_trend = "declining"

            # 校准评分（置信度与实际准确率的一致性）
            calibration_score = 0.0
            if not self.model_predictions.empty and "predicted" in self.model_predictions.columns:
                try:
                    # 简化的校准评分计算
                    predicted = self.model_predictions["predicted"].values
                    actual = self.model_predictions["actual"].values

                    if len(predicted) == len(confidence_scores):
                        # 计算预测准确性
                        prediction_errors = np.abs(predicted - actual)
                        normalized_errors = prediction_errors / (np.abs(actual) + 1e-8)

                        # 高置信度预测应该有更低的错误率
                        high_conf_mask = confidence_scores >= 0.7
                        low_conf_mask = confidence_scores < 0.7

                        if np.sum(high_conf_mask) > 0 and np.sum(low_conf_mask) > 0:
                            high_conf_error = np.mean(normalized_errors[high_conf_mask])
                            low_conf_error = np.mean(normalized_errors[low_conf_mask])

                            # 校准评分：高置信度预测的错误率应该更低
                    if low_conf_error > high_conf_error:
                        calibration_score = 1.0 - (
                            high_conf_error / (low_conf_error + 1e-8)
                        )
                    else:
                        calibration_score = 0.0

                    calibration_score = max(0.0, min(1.0, calibration_score))

                except Exception as e:
                    logger.warning(f"校准评分计算失败: {e}")

            return {
                "confidence_stats": confidence_stats,
                "confidence_distribution": confidence_distribution,
                "high_confidence_ratio": float(high_confidence_ratio),
                "confidence_trend": confidence_trend,
                "calibration_score": float(calibration_score),
            }

        except Exception as e:
            logger.error(f"模型置信度分布计算失败: {e}")
            return {
                "confidence_stats": {},
                "confidence_distribution": {},
                "high_confidence_ratio": 0.0,
                "confidence_trend": "stable",
                "calibration_score": 0.0,
            }

    def calculate_all_model_metrics(self) -> dict[str, Any]:
        """计算所有模型特定指标
        
        Returns:
            包含所有模型指标的综合字典

        """
        try:
            return {
                "prediction_accuracy": self.calculate_prediction_accuracy(),
                "feature_importance_ranking": self.calculate_feature_importance_ranking(),
                "overfitting_detection": self.calculate_overfitting_detection(),
                "model_confidence_distribution": self.calculate_model_confidence_distribution(),
            }
        except Exception as e:
            logger.error(f"模型指标综合计算失败: {e}")
