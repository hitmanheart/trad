import pandas as pd

from core.trading_context import TradingContext


class PositionSizer:
    """
    统一仓位定尺器，根据多源输入决定最终仓位。
    """

    def __init__(self, risk_manager, env_policy, context: TradingContext):
        """
        初始化 PositionSizer。

        Args:
            risk_manager: 风险管理器实例。
            env_policy: 环境策略实例。
            context: 交易上下文实例。
        """
        self.risk_manager = risk_manager
        self.env_policy = env_policy
        self.context = context

    def determine_target_positions(self, raw_signals: pd.DataFrame) -> pd.DataFrame:
        """
        根据原始信号、风险限制和环境策略，计算最终的目标仓位。

        Args:
            raw_signals (pd.DataFrame): 策略生成的原始信号，包含 'symbol' 和 'signal_strength'。

        Returns:
            pd.DataFrame: 包含 'symbol' 和 'target_position' 的最终仓位 DataFrame。
        """
        # 1. 获取环境调整因子
        adjustment_factor = self.env_policy.get_adjustment_factor()

        # 2. 应用调整因子到原始信号
        adjusted_signals = raw_signals.copy()
        adjusted_signals["adjusted_strength"] = (
            adjusted_signals["signal_strength"] * adjustment_factor
        )

        # 3. 转换为字典格式以供风险模型使用
        signal_dict = adjusted_signals.set_index("symbol")["adjusted_strength"].to_dict()

        # 4. 获取风险模型建议的仓位
        risk_adjusted_positions = self.risk_manager.size_positions(signal_dict, 100000)

        # 5. 使用交易上下文进一步调整仓位
        final_positions = self.context.size_positions(risk_adjusted_positions, 100000)
        final_positions_df = pd.DataFrame(
            list(final_positions.items()), columns=["symbol", "target_position"]
        )

        # 6. TODO: 在此可以加入更多逻辑，例如组合优化

        return final_positions_df[["symbol", "target_position"]]
