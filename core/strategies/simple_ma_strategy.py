from datetime import datetime
from typing import Any, Dict

from .base_strategy import BaseStrategy


class SimpleMAStrategy(BaseStrategy):
    """
    一个简单的移动平均线交叉策略。
    当短期均线上穿长期均线时，产生买入信号 (1.0)。
    当短期均线下穿长期均线时，产生卖出信号 (-1.0)。
    其他情况无信号 (0.0)。
    """

    def __init__(self, config: dict):
        """
        初始化策略，并从配置中读取均线周期。
        """
        super().__init__(config)
        self.short_window = self.params.get("short_window", 20)
        self.long_window = self.params.get("long_window", 50)
        if self.short_window >= self.long_window:
            raise ValueError("短期均线周期必须小于长期均线周期")

    def generate_signals(
        self, timestamp: datetime, market_snapshot: Dict[str, Any], market_data: Any
    ) -> Dict[str, float]:
        """
        根据市场数据为每个代码生成交易信号。

        Args:
            timestamp (datetime): 当前时间戳。
            market_snapshot (Dict[str, Any]): 当前市场快照。
            market_data (Any): 历史市场数据提供者。

        Returns:
            Dict[str, float]: 目标仓位字典, e.g., {'AAPL': 1.0, 'GOOG': -1.0}
        """
        signals = {}
        for symbol in self.symbols:
            # 获取计算所需的最少历史数据
            required_days = self.long_window + 1
            hist_data = market_data.get_history_for_symbol(symbol, timestamp, required_days)

            if hist_data is None or len(hist_data) < self.long_window:
                signals[symbol] = 0.0
                continue

            if "close" not in hist_data.columns:
                # 如果没有 'close' 列，则跳过这个 symbol
                signals[symbol] = 0.0
                continue

            # 计算移动平均线
            short_mavg = hist_data["close"].rolling(window=self.short_window).mean()
            long_mavg = hist_data["close"].rolling(window=self.long_window).mean()

            # 确保有足够的数据来判断交叉
            if len(long_mavg.dropna()) < 2:
                signals[symbol] = 0.0
                continue

            # 获取最新的两个时间点的值
            prev_short = short_mavg.iloc[-2]
            curr_short = short_mavg.iloc[-1]
            prev_long = long_mavg.iloc[-2]
            curr_long = long_mavg.iloc[-1]

            # 判断金叉 (上穿)
            if curr_short > curr_long and prev_short <= prev_long:
                signals[symbol] = 1.0
            # 判断死叉 (下穿)
            elif curr_short < curr_long and prev_short >= prev_long:
                signals[symbol] = -1.0
            else:
                signals[symbol] = 0.0  # 无信号，保持现有仓位

        return signals
