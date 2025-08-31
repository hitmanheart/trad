from typing import TYPE_CHECKING, Any, Dict

import pandas as pd

from core.strategies.base_strategy import BaseStrategy

if TYPE_CHECKING:
    from datetime import datetime


class MockStrategy(BaseStrategy):
    """
    一个用于测试的简单模拟策略。
    它基于两个移动平均线的交叉来生成信号。
    """

    def __init__(self, config: dict):
        super().__init__(config)
        # 从参数中获取移动平均线的周期
        self.fast_ma = int(self.params.get("fast_ma", 10))
        self.slow_ma = int(self.params.get("slow_ma", 30))

    def generate_signals(
        self, timestamp: "datetime", market_snapshot: Dict[str, Any], market_data: Any
    ) -> Dict[str, float]:
        """
        根据移动平均线生成交易信号。

        Args:
            timestamp: 当前事件的时间戳。
            market_snapshot: 当前市场快照。
            market_data: 包含历史数据的MarketData对象。

        Returns:
            一个包含目标仓位比例的字典。
        """
        signals = {}
        for symbol in self.symbols:
            # 使用 timestamp 获取当前日期之前的历史数据
            history = market_data.get_history_for_symbol(symbol, date=timestamp, lookback_days=self.slow_ma)

            if history is None or history.empty or len(history) < self.slow_ma:
                continue

            # 确保历史数据中有 'close' 列
            if "close" not in history.columns:
                continue

            fast_ma = history["close"].rolling(window=self.fast_ma).mean().iloc[-1]
            slow_ma = history["close"].rolling(window=self.slow_ma).mean().iloc[-1]

            if pd.isna(fast_ma) or pd.isna(slow_ma):
                continue

            if fast_ma > slow_ma:
                signals[symbol] = 1.0  # 买入信号，目标仓位100%
            elif fast_ma < slow_ma:
                signals[symbol] = 0.0  # 卖出信号，目标仓位0%

        return signals
