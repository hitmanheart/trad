import numpy as np
import pandas as pd

from .base_strategy import BaseStrategy


class SimpleMAStrategy(BaseStrategy):
    """
    一个简单的移动平均线交叉策略。
    当短期均线上穿长期均线时，产生买入信号 (1)。
    当短期均线下穿长期均线时，产生卖出信号 (-1)。
    """

    def generate_signals(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        根据收盘价计算移动平均线并生成信号。

        Args:
            data (pd.DataFrame): 市场数据，必须包含 'close' 列。

        Returns:
            pd.DataFrame: 包含 'signal' 列的 DataFrame。
        """
        if "close" not in data.columns:
            raise ValueError("数据中必须包含 'close' 列")

        short_window = self.params.get("short_window", 5)
        long_window = self.params.get("long_window", 20)

        signals = pd.DataFrame(index=data.index)
        signals["signal"] = 0.0

        # 计算移动平均线
        signals["short_mavg"] = data["close"].rolling(window=short_window, min_periods=1, center=False).mean()
        signals["long_mavg"] = data["close"].rolling(window=long_window, min_periods=1, center=False).mean()

        # 创建信号
        signals["signal"][short_window:] = np.where(
            signals["short_mavg"][short_window:] > signals["long_mavg"][short_window:], 1.0, 0.0
        )
        signals["positions"] = signals["signal"].diff()

        # 将信号简化为买入(1)和卖出(-1)
        signals["signal"] = signals["positions"].apply(lambda x: 1 if x > 0 else (-1 if x < 0 else 0))

        return signals[["signal"]]
