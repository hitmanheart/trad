"""MoE专用灰度发布策略

该模块实现了专门针对MoE（Mixture of Experts）系统的灰度发布策略，
集成现有的canary决策引擎，支持智能化的三阶段发布流程。
"""

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from zinfra.logging.log_config import get_logger
from zcore.rules.governance.canary_policy import BaseCanaryPolicy

logger = get_logger(__name__)


def get_feature_flag(key: str, default: Any = None) -> Any:
    """获取feature_flags.json中的配置：
    Args:
        key: 配置键，支持点分隔的嵌套键（如"moe_selector.canary_config"）
        default: 默认值
    Returns:
        配置值或默认值
    """
    try:
        config_path = Path(__file__).parent.parent.parent / "config" / "feature_flags.json"

        if not config_path.exists():
            logger.warning(f"feature_flags.json不存在: {config_path}")
            return default

        with open(config_path, encoding="utf-8") as f:
            config_data = json.load(f)

        # 支持点分隔的嵌套键
        keys = key.split(".")
        value = config_data

        for k in keys:
            if isinstance(value, dict) and k in value:
                value = value[k]
            else:
                return default

        return value

    except Exception as e:
        logger.error(f"读取feature_flags配置失败: {e}")
        return default


class MoECanaryPolicy(BaseCanaryPolicy):
    """MoE专用灰度发布策略

    该策略专门针对MoE系统的特点，评估以下关键指标：
    1. 选股准确率对比
    2. 系统响应时间
    3. 专家预测一致性
    4. 错误率监控
    支持三阶段智能发布：内部验证 -> 扩大验证 -> 全量发布
    """

    def __init__(self, config: dict[str, Any] = None):
        # 如果没有提供配置，从feature_flags.json加载
        if config is None:
            config = get_feature_flag("moe_selector.canary_config", {})

        super().__init__(config)

        # 从配置中获取监控指标权重
        self.config = config
        self.metrics_config = config.get("monitoring_metrics", {})
        self.stages = config.get("stages", config.get("rollout_stages", {}))
        self.decision_config = config.get("decision_strategy", config.get("decision_policy", {}))

        # 默认权重配置
        self.default_weights = {
            "stock_selection_accuracy": 0.4,
            "system_response_time": 0.3,
            "expert_consensus_score": 0.2,
            "error_rate": 0.1,
        }

    def reload_config(self):
        """重新加载配置"""
        new_config = get_feature_flag("moe_selector.canary_config", {})
        self.config = new_config
        self.metrics_config = new_config.get("monitoring_metrics", {})
        self.stages = new_config.get("stages", new_config.get("rollout_stages", {}))
        self.decision_config = new_config.get(
            "decision_strategy",
            new_config.get("decision_policy", {}),
        )
        logger.info("MoE灰度策略配置已重新加载")

    def evaluate(
        self,
        champion_performance: pd.DataFrame,
        challenger_performance: pd.DataFrame,
        **kwargs,
    ) -> dict[str, Any]:
        """评估MoE挑战者相对于冠军策略的表现
        Args:
            champion_performance: 冠军策略表现数据
            challenger_performance: MoE挑战者表现数据
            **kwargs: 额外参数，可包含专家预测数据：
        Returns:
            包含详细评估结果的字典
        """
        if champion_performance.empty or challenger_performance.empty:
            return {
                "error": "Performance data is empty",
                "overall_score": 0.0,
                "recommendation": "ROLLBACK",
            }

        evaluation_results = {}

        # 1. 选股准确率评估
        accuracy_score = self._evaluate_stock_selection_accuracy(
            champion_performance,
            challenger_performance,
        )
        evaluation_results["stock_selection_accuracy"] = accuracy_score

        # 2. 系统响应时间评估
        response_time_score = self._evaluate_response_time(
            champion_performance,
            challenger_performance,
        )
        evaluation_results["system_response_time"] = response_time_score

        # 3. 专家一致性评估
        consensus_score = self._evaluate_expert_consensus(
            challenger_performance,
            kwargs.get("expert_predictions", pd.DataFrame()),
        )
        evaluation_results["expert_consensus_score"] = consensus_score

        # 4. 错误率评估
        error_rate_score = self._evaluate_error_rate(
            champion_performance,
            challenger_performance,
        )
        evaluation_results["error_rate"] = error_rate_score

        # 计算加权总分
        overall_score = self._calculate_weighted_score(evaluation_results)
        evaluation_results["overall_score"] = overall_score

        # 添加元数据
        evaluation_results.update(
            {
                "evaluation_timestamp": datetime.now().isoformat(),
                "champion_samples": len(champion_performance),
                "challenger_samples": len(challenger_performance),
                "evaluation_period_days": self._calculate_evaluation_period(challenger_performance),
            }
        )

        return evaluation_results

    def should_promote_stage(self, stage_name: str, metrics: dict[str, Any]) -> bool:
        """判断是否应该推进到下一阶段

        Args:
            stage_name: 当前阶段名称
            metrics: 当前阶段的指标数据
        Returns:
            是否应该推进

        """
        if stage_name not in self.stages:
            return False

        stage_config = self.stages[stage_name]
        success_criteria = stage_config.get("success_criteria", {})

        # 检查样本数要求
        min_sample_size = self.decision_config.get("min_sample_size", 100)
        if metrics.get("sample_size", 0) < min_sample_size:
            return False

        # 检查各项指标是否达标
        accuracy = metrics.get("accuracy", 0.0)
        min_accuracy = success_criteria.get("min_accuracy", 0.75)
        if accuracy < min_accuracy:
            return False

        response_time = metrics.get("response_time_ms", float("inf"))
        max_response_time = success_criteria.get("max_response_time_ms", 500)
        if response_time > max_response_time:
            return False

        error_rate = metrics.get("error_rate", 1.0)
        max_error_rate = success_criteria.get("max_error_rate", 0.05)
        if error_rate > max_error_rate:
            return False

        return True

    def should_rollback(self, stage_name: str, metrics: dict[str, Any]) -> bool:
        """判断是否应该回滚

        Args:
            stage_name: 当前阶段名称
            metrics: 当前阶段的指标数据
        Returns:
            是否应该回滚

        """
        if stage_name not in self.stages:
            return True

        stage_config = self.stages[stage_name]
        success_criteria = stage_config.get("success_criteria", {})

        # 严重失败的阈值（比成功标准更严格）
        accuracy = metrics.get("accuracy", 0.0)
        min_accuracy = success_criteria.get("min_accuracy", 0.75)
        if accuracy < min_accuracy * 0.8:  # 低于成功标准80%
            return True

        response_time = metrics.get("response_time_ms", 0)
        max_response_time = success_criteria.get("max_response_time_ms", 500)
        if response_time > max_response_time * 2:  # 超过成功标准2倍
            return True

        error_rate = metrics.get("error_rate", 0.0)
        max_error_rate = success_criteria.get("max_error_rate", 0.05)
        if error_rate > max_error_rate * 3:  # 超过成功标准3倍
            return True

        return False

    def should_route_to_canary(self, trace_id: str, current_stage: str) -> bool:
        """基于trace_id判断是否应该路由到灰度版
        Args:
            trace_id: 请求的trace_id
            current_stage: 当前灰度阶段

        Returns:
            是否路由到灰度版

        """
        if current_stage not in self.stages:
            return False

        stage_config = self.stages[current_stage]
        traffic_percentage = stage_config.get(
            "traffic_percentage", stage_config.get("percentage", 0)
        )

        # 基于trace_id哈希的一致性路由
        hash_value = hash(trace_id) % 100
        return hash_value < traffic_percentage

    def decide(self, evaluation_result: dict[str, Any]) -> str:
        """根据评估结果做出灰度发布决策

        Args:
            evaluation_result: evaluate方法返回的评估结果
        Returns:
            决策结果: 'PROMOTE', 'ROLLBACK', 'MAINTAIN'

        """
        return self.make_decision(evaluation_result)

    def make_decision(self, evaluation_result: dict[str, Any]) -> str:
        """基于评估结果做出灰度发布决策

        Args:
            evaluation_result: evaluate方法返回的评估结果
        Returns:
            决策结果: 'PROMOTE', 'ROLLBACK', 'MAINTAIN'

        """
        if "error" in evaluation_result:
            return "ROLLBACK"

        overall_score = evaluation_result.get("overall_score", 0.0)
        samples_count = evaluation_result.get("challenger_samples", 0)
        evaluation_period = evaluation_result.get("evaluation_period_days", 0)

        # 检查最小样本数要求
        min_samples = self.decision_config.get("min_samples_required", 100)
        if samples_count < min_samples:
            return "MAINTAIN"

        # 检查评估周期要求
        min_evaluation_hours = self.decision_config.get("min_evaluation_hours", 24)
        if evaluation_period * 24 < min_evaluation_hours:
            return "MAINTAIN"

        # 基于综合得分决策
        if overall_score >= 0.1:  # 显著优于冠军策略
            return "PROMOTE"
        if overall_score <= -0.15:  # 显著劣于冠军策略
            return "ROLLBACK"
        return "MAINTAIN"

    def get_current_stage_config(self, current_percentage: float) -> dict[str, Any]:
        """根据当前发布百分比获取对应阶段的配置

        Args:
            current_percentage: 当前发布百分比
        Returns:
            当前阶段的配置信息

        """
        for stage_name, stage_config in self.rollout_stages.items():
            stage_percentage = stage_config.get("percentage", 0)
            if current_percentage <= stage_percentage:
                return {
                    "stage_name": stage_name,
                    "config": stage_config,
                    "next_percentage": stage_percentage,
                }

        # 默认返回全量发布配置
        return {
            "stage_name": "full_rollout",
            "config": self.rollout_stages.get("full_rollout", {}),
            "next_percentage": 100,
        }

    def _evaluate_stock_selection_accuracy(
        self,
        champion_perf: pd.DataFrame,
        challenger_perf: pd.DataFrame,
    ) -> dict[str, float]:
        """评估选股准确率"""
        champion_accuracy = champion_perf.get("accuracy", pd.Series()).mean()
        challenger_accuracy = challenger_perf.get("accuracy", pd.Series()).mean()

        if pd.isna(champion_accuracy) or pd.isna(challenger_accuracy):
            return {"score": 0.0, "champion": 0.0, "challenger": 0.0, "diff": 0.0}

        diff = challenger_accuracy - champion_accuracy
        threshold = self.metrics_config.get(
            "stock_selection_accuracy",
            {},
        ).get("threshold_diff", 0.02)

        # 标准化得分：超过阈值为正，低于阈值为负
        score = diff / threshold if threshold > 0 else 0.0

        return {
            "score": np.clip(score, -2.0, 2.0),  # 限制在[-2, 2]范围内
            "champion": float(champion_accuracy),
            "challenger": float(challenger_accuracy),
            "diff": float(diff),
        }

    def _evaluate_response_time(
        self,
        champion_perf: pd.DataFrame,
        challenger_perf: pd.DataFrame,
    ) -> dict[str, float]:
        """评估系统响应时间"""
        champion_time = champion_perf.get("response_time_ms", pd.Series()).mean()
        challenger_time = challenger_perf.get("response_time_ms", pd.Series()).mean()

        if pd.isna(champion_time) or pd.isna(challenger_time):
            return {"score": 0.0, "champion": 0.0, "challenger": 0.0, "degradation_ratio": 1.0}

        degradation_ratio = challenger_time / champion_time if champion_time > 0 else 1.0
        max_degradation = self.metrics_config.get(
            "system_response_time",
            {},
        ).get("max_degradation_ratio", 1.5)

        # 响应时间越低越好，超过最大允许退化比例则为负
        if degradation_ratio <= 1.0:
            score = (1.0 - degradation_ratio) * 2.0  # 改善时给正分
        else:
            score = (max_degradation - degradation_ratio) / (max_degradation - 1.0)

        return {
            "score": np.clip(score, -2.0, 2.0),
            "champion": float(champion_time),
            "challenger": float(challenger_time),
            "degradation_ratio": float(degradation_ratio),
        }

    def _evaluate_expert_consensus(
        self,
        challenger_perf: pd.DataFrame,
        expert_predictions: pd.DataFrame,
    ) -> dict[str, float]:
        """评估专家预测一致性"""
        if expert_predictions.empty:
            return {"score": 0.0, "consensus": 0.0}

        # 计算专家预测的一致性（标准差的倒数）
        if "expert_predictions" in expert_predictions.columns:
            predictions = expert_predictions["expert_predictions"]
            if len(predictions) > 1:
                consensus = 1.0 / (1.0 + predictions.std())
            else:
                consensus = 1.0
        else:
            consensus = challenger_perf.get("consensus_score", pd.Series()).mean()
            if pd.isna(consensus):
                consensus = 0.0

        min_consensus = self.metrics_config.get(
            "expert_consensus_score",
            {},
        ).get("min_consensus", 0.7)

        # 一致性得分：高于最小要求为正分
        score = (consensus - min_consensus) / (1.0 - min_consensus) if min_consensus < 1.0 else 0.0

        return {
            "score": np.clip(score, -2.0, 2.0),
            "consensus": float(consensus),
        }

    def _evaluate_error_rate(
        self,
        champion_perf: pd.DataFrame,
        challenger_perf: pd.DataFrame,
    ) -> dict[str, float]:
        """评估错误率"""
        champion_errors = champion_perf.get("error_count", pd.Series()).sum()
        challenger_errors = challenger_perf.get("error_count", pd.Series()).sum()

        champion_total = len(champion_perf)
        challenger_total = len(challenger_perf)

        champion_rate = champion_errors / champion_total if champion_total > 0 else 0.0
        challenger_rate = challenger_errors / challenger_total if challenger_total > 0 else 0.0

        max_error_rate = self.metrics_config.get("error_rate", {}).get("max_error_rate", 0.01)

        # 错误率越低越好
        if challenger_rate <= max_error_rate:
            score = (max_error_rate - challenger_rate) / max_error_rate
        else:
            score = -1.0  # 超过最大允许错误率给负分
        return {
            "score": np.clip(score, -2.0, 2.0),
            "champion": float(champion_rate),
            "challenger": float(challenger_rate),
            "diff": float(challenger_rate - champion_rate),
        }

    def _calculate_weighted_score(self, evaluation_results: dict[str, Any]) -> float:
        """计算加权总分"""
        total_score = 0.0
        total_weight = 0.0

        for metric_name, default_weight in self.default_weights.items():
            if metric_name in evaluation_results:
                metric_result = evaluation_results[metric_name]
                if isinstance(metric_result, dict) and "score" in metric_result:
                    weight = self.metrics_config.get(metric_name, {}).get("weight", default_weight)
                    if self.metrics_config.get(metric_name, {}).get("enabled", True):
                        total_score += metric_result["score"] * weight
                        total_weight += weight

        return total_score / total_weight if total_weight > 0 else 0.0

    def _calculate_evaluation_period(self, performance_data: pd.DataFrame) -> float:
        """计算评估周期（天数）"""
        if performance_data.empty or "timestamp" not in performance_data.columns:
            return 0.0

        timestamps = pd.to_datetime(performance_data["timestamp"])
        if len(timestamps) < 2:
            return 0.0

        period = (timestamps.max() - timestamps.min()).total_seconds() / (24 * 3600)
        return float(period)
