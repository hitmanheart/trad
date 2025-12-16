"""增强奖励机制模块

提供多层次的奖励计算和评估功能,包括:
- 基础奖励计算
- 动态权重调整
- 风险调整奖励
- 时间衰减奖励
- 趋势奖励
"""

import logging
from typing import Any

from share.contracts.reward_function_contracts import (
    RewardCalculationContext,
    RewardResult,
)
from zcore.algorithms.evaluation.reward_registry import RewardFunctionRegistry

logger = logging.getLogger(__name__)


class EnhancedRewardMechanism:
    """增强奖励机制

    提供多层次的奖励计算和评估功能,包括:
    - 基础奖励计算
    - 动态权重调整
    - 风险调整奖励
    - 时间衰减奖励
    - 趋势奖励
    """

    def __init__(self, registry: RewardFunctionRegistry | None = None):
        """初始化增强奖励机制

        Args:
            registry: 奖励函数注册表

        """
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")
        self.registry = registry or RewardFunctionRegistry()
        self.reward_history: list[dict[str, Any]] = []
        self.dynamic_weights: dict[str, float] = {}
        self.performance_metrics: dict[str, float] = {}

    def calculate_enhanced_reward(
        self,
        context: RewardCalculationContext,
        enhancement_config: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """计算增强奖励

        Args:
            context: 奖励计算上下文
            enhancement_config: 增强配置

        Returns:
            增强奖励结果字典

        """
        enhancement_config = enhancement_config or {}
        # 调用奖励计算
        base_rewards = self.registry.calculate_total_reward(context)
        # 应用增强策略
        enhanced_rewards = self._apply_enhancements(
            base_rewards, context, enhancement_config,
        )
        # 记录奖励历史
        self._record_reward_history(enhanced_rewards, context)
        # 安全导入pandas
        try:
            import pandas as pd
            timestamp = pd.Timestamp.now()
        except Exception:
            from datetime import datetime
            timestamp = datetime.now()

        return {
            "base_rewards": base_rewards,
            "enhanced_rewards": enhanced_rewards,
            "total_score": self._calculate_total_score(enhanced_rewards),
            "context": context,
            "timestamp": timestamp,
        }

    def _apply_enhancements(
        self,
        base_rewards: dict[str, RewardResult],
        context: RewardCalculationContext,
        config: dict[str, Any],
    ) -> dict[str, RewardResult]:
        """应用增强策略"""
        enhanced_rewards = base_rewards.copy()
        # 动态权重调整
        if config.get("enable_dynamic_weights", True):
            enhanced_rewards = self._apply_dynamic_weights(enhanced_rewards, context)
        # 风险调整
        if config.get("enable_risk_adjustment", True):
            enhanced_rewards = self._apply_risk_adjustment(enhanced_rewards, context)
        # 时间衰减
        if config.get("enable_time_decay", False):
            enhanced_rewards = self._apply_time_decay(enhanced_rewards, context)
        # 趋势奖励
        if config.get("enable_trend_reward", False):
            enhanced_rewards = self._apply_trend_reward(enhanced_rewards, context)
        return enhanced_rewards

    def _apply_dynamic_weights(
        self,
        rewards: dict[str, RewardResult],
        context: RewardCalculationContext,
    ) -> dict[str, RewardResult]:
        """应用动态权重调整"""
        if not self.dynamic_weights:
            return rewards
        adjusted_rewards = {}
        for name, reward in rewards.items():
            weight_multiplier = self.dynamic_weights.get(name, 1.0)
            # 确保 metadata 是字典类型
            metadata = reward.metadata if isinstance(reward.metadata, dict) else {}
            adjusted_reward = RewardResult(
                function_name=name,  # 添加缺失的function_name参数
                value=reward.value * weight_multiplier,
                weight=reward.weight,
                metadata={
                    **metadata,
                    "dynamic_weight_multiplier": weight_multiplier,
                },
            )
            adjusted_rewards[name] = adjusted_reward
        return adjusted_rewards

    def _apply_risk_adjustment(
        self,
        rewards: dict[str, RewardResult],
        context: RewardCalculationContext,
    ) -> dict[str, RewardResult]:
        """应用风险调整"""
        risk_factor = self._calculate_risk_factor(context)
        adjusted_rewards = {}
        for name, reward in rewards.items():
            # 高风险情况下降低奖励
            risk_adjusted_value = reward.value * (1.0 - risk_factor * 0.5)
            # 确保 metadata 是字典类型
            metadata = reward.metadata if isinstance(reward.metadata, dict) else {}
            adjusted_reward = RewardResult(
                function_name=name,  # 添加缺失的function_name参数
                value=risk_adjusted_value,
                weight=reward.weight,
                metadata={
                    **metadata,
                    "risk_factor": risk_factor,
                    "risk_adjustment": risk_adjusted_value - reward.value,
                },
            )
            adjusted_rewards[name] = adjusted_reward
        return adjusted_rewards

    def _apply_time_decay(
        self,
        rewards: dict[str, RewardResult],
        context: RewardCalculationContext,
    ) -> dict[str, RewardResult]:
        """应用时间衰减"""
        # 简单的时间衰减实现
        decay_factor = 0.95  # 每个时间步骤减少5%
        adjusted_rewards = {}
        for name, reward in rewards.items():
            decayed_value = reward.value * decay_factor
            # 确保 metadata 是字典类型
            metadata = reward.metadata if isinstance(reward.metadata, dict) else {}
            adjusted_reward = RewardResult(
                function_name=name,  # 添加缺失的function_name参数
                value=decayed_value,
                weight=reward.weight,
                metadata={
                    **metadata,
                    "time_decay_factor": decay_factor,
                    "time_decay_adjustment": decayed_value - reward.value,
                },
            )
            adjusted_rewards[name] = adjusted_reward
        return adjusted_rewards

    def _apply_trend_reward(
        self,
        rewards: dict[str, RewardResult],
        context: RewardCalculationContext,
    ) -> dict[str, RewardResult]:
        """应用趋势奖励"""
        trend_bonus = self._calculate_trend_bonus(context)
        adjusted_rewards = {}
        for name, reward in rewards.items():
            trend_adjusted_value = reward.value + trend_bonus
            # 确保 metadata 是字典类型
            metadata = reward.metadata if isinstance(reward.metadata, dict) else {}
            adjusted_reward = RewardResult(
                function_name=name,  # 添加缺失的function_name参数
                value=trend_adjusted_value,
                weight=reward.weight,
                metadata={
                    **metadata,
                    "trend_bonus": trend_bonus,
                },
            )
            adjusted_rewards[name] = adjusted_reward
        return adjusted_rewards

    def _calculate_risk_factor(self, context: RewardCalculationContext) -> float:
        """计算风险因子"""
        try:
            # 安全访问returns属性
            returns = getattr(context, "returns", None)
            if returns is not None:
                # 安全导入numpy
                try:
                    import numpy as np
                    volatility = np.std(returns)
                    # 将波动率映射到0-1区间
                    risk_factor = min(volatility / 0.5, 1.0)  # 假设50%波动率为高风险
                    return risk_factor
                except Exception:
                    # 如果没有numpy，使用内置标准差计算
                    if len(returns) > 1:
                        mean = sum(returns) / len(returns)
                        variance = sum((x - mean) ** 2 for x in returns) / len(returns)
                        # 简单估算标准差
                        volatility = variance ** 0.5
                        risk_factor = min(volatility / 0.5, 1.0)
                        return risk_factor
            return 0.0
        except Exception as e:
            self.logger.warning(f"风险因子计算失败: {e}")
            return 0.0

    def _calculate_trend_bonus(self, context: RewardCalculationContext) -> float:
        """计算趋势奖励"""
        try:
            # 安全访问returns属性
            returns = getattr(context, "returns", None)
            if returns is not None:
                # 安全导入numpy
                try:
                    import numpy as np
                    recent_returns = returns[-10:]  # 最近10个收益
                    if len(recent_returns) > 1:
                        trend = np.mean(np.diff(recent_returns))
                        # 正趋势给予奖励,负趋势给予惩罚
                        return trend * 0.1  # 调整系数
                except Exception:
                    # 如果没有numpy，使用内置计算
                    recent_returns = returns[-10:]  # 最近10个收益
                    if len(recent_returns) > 1:
                        diffs = [
                            recent_returns[i] - recent_returns[i-1]
                            for i in range(1, len(recent_returns))
                        ]
                        if diffs:
                            trend = sum(diffs) / len(diffs)
                            # 正趋势给予奖励,负趋势给予惩罚
                            return trend * 0.1  # 调整系数
            return 0.0
        except Exception as e:
            self.logger.warning(f"趋势奖励计算失败: {e}")
            return 0.0

    def _calculate_total_score(self, rewards: dict[str, RewardResult]) -> float:
        """计算总分"""
        total_score = 0.0
        total_weight = 0.0
        for reward in rewards.values():
            total_score += reward.value * reward.weight
            total_weight += reward.weight
        return total_score / total_weight if total_weight > 0 else 0.0

    def _record_reward_history(
        self,
        rewards: dict[str, RewardResult],
        context: RewardCalculationContext,
    ):
        """记录奖励历史"""
        # 安全导入pandas
        try:
            import pandas as pd
            timestamp = pd.Timestamp.now()
        except Exception:
            from datetime import datetime
            timestamp = datetime.now()

        history_entry = {
            "timestamp": timestamp,
            "trader_type": (
                getattr(context.trader_type, "value", None)
                if context.trader_type
                else None
            ),
            "rewards": {name: reward.value for name, reward in rewards.items()},
            "total_score": self._calculate_total_score(rewards),
            "context_summary": self._summarize_context(context),
        }
        self.reward_history.append(history_entry)
        # 保持历史记录在合理范围内
        if len(self.reward_history) > 1000:
            self.reward_history = self.reward_history[-500:]

    def _summarize_context(self, context: RewardCalculationContext) -> dict[str, Any]:
        """总结上下文信息"""
        summary = {
            "trader_type": (
                getattr(context.trader_type, "value", None)
                if context.trader_type
                else None
            ),
        }
        # 安全访问returns属性
        returns = getattr(context, "returns", None)
        if returns is not None:
            summary["returns_count"] = len(returns)
            # 安全导入numpy
            try:
                import numpy as np
                summary["mean_return"] = float(np.mean(returns))
            except Exception:
                # 如果没有numpy，使用内置平均值计算
                if returns:
                    summary["mean_return"] = float(sum(returns) / len(returns))
        return summary

    def update_dynamic_weights(self, performance_feedback: dict[str, float]):
        """更新动态权重"""
        for function_name, performance in performance_feedback.items():
            # 基于性能调整权重
            if performance > 0.8:  # 高性能
                self.dynamic_weights[function_name] = 1.2
            elif performance < 0.3:  # 低性能
                self.dynamic_weights[function_name] = 0.8
            else:  # 中等性能
                self.dynamic_weights[function_name] = 1.0
        self.logger.info(f"动态权重已更新: {self.dynamic_weights}")

    def get_reward_statistics(self) -> dict[str, Any]:
        """获取奖励统计信息"""
        if not self.reward_history:
            return {"message": "暂无奖励历史记录"}

        # 安全导入pandas
        try:
            import pandas as pd
            df = pd.DataFrame(self.reward_history)
            stats = {
                "total_records": len(self.reward_history),
                "date_range": {
                    "start": df["timestamp"].min().isoformat(),
                    "end": df["timestamp"].max().isoformat(),
                },
                "score_statistics": {
                    "mean": float(df["total_score"].mean()),
                    "std": float(df["total_score"].std()),
                    "min": float(df["total_score"].min()),
                    "max": float(df["total_score"].max()),
                },
                "trader_type_distribution": df["trader_type"].value_counts().to_dict(),
            }
            return stats
        except Exception:
            # 如果没有pandas，使用内置统计方法
            stats = {
                "total_records": len(self.reward_history),
                "message": "pandas未安装，无法提供详细统计信息",
            }
            return stats

    def export_reward_history(self, filepath: str) -> bool:
        """导出奖励历史"""
        try:
            # 安全导入pandas
            try:
                import pandas as pd
                df = pd.DataFrame(self.reward_history)
                df.to_csv(filepath, index=False)
                self.logger.info(f"奖励历史已导出到: {filepath}")
                return True
            except Exception:
                self.logger.error("导出奖励历史失败: pandas未安装")
                return False
        except Exception as e:
            self.logger.error(f"导出奖励历史失败: {e}")
            return False
