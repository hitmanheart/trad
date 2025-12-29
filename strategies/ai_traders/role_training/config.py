"""
文件路径：strategies/ai_traders/role_training/config.py
文件名：config.py
主要职责：角色训练引擎的角色特定配置数据结构与校验逻辑。
"""

from dataclasses import dataclass, field

from .types import RoleType


@dataclass
class RoleSpecificConfig:
    """角色特定配置"""

    role_type: RoleType = RoleType.TREND
    risk_tolerance: float = 0.5  # 风险容忍度 [0.0, 1.0]
    holding_period_preference: str = "medium"  # "short", "medium", "long"
    feature_importance_weights: dict[str, float] = field(
        default_factory=lambda: {
            # 技术指标权重
            "rsi": 0.15,
            "macd": 0.15,
            "ma_trend": 0.10,
            # 基本面权重
            "pe_ratio": 0.12,
            "pb_ratio": 0.08,
            "roe": 0.10,
            # 市场环境权重
            "volatility": 0.12,
            "volume_trend": 0.08,
            "market_sentiment": 0.10,
        },
    )
    evaluation_metrics_weights: dict[str, float] = field(default_factory=dict)  # 评估指标权重
    model_complexity_preference: str = "moderate"  # "simple", "moderate", "complex"

    def __post_init__(self):
        """配置验证"""
        # 验证特征权重总和为1
        if self.feature_importance_weights:
            total_weight = sum(self.feature_importance_weights.values())
            if abs(total_weight - 1.0) > 0.01:
                raise ValueError(
                    f"Feature weights sum must be 1.0 (特征权重总和必须为1.0), got {total_weight}",
                )

        # 验证风险容忍度范围
        if not 0 <= self.risk_tolerance <= 1:
            raise ValueError(
                f"Risk tolerance must be between 0 and 1 (风险容忍度必须在0-1范围内)，当前为{self.risk_tolerance}",
            )

        # 设置评估指标权重默认值
        if not self.evaluation_metrics_weights:
            self.evaluation_metrics_weights = {}


__all__ = ["RoleSpecificConfig"]
