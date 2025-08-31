import pandas as pd
import talib

from indicators.base import BaseIndicator


class SMACrossover(BaseIndicator):
    """
    计算快慢两条移动平均线的交叉信号。
    """

    def __init__(self, fast_period: int = 10, slow_period: int = 30):
        """
        初始化 SMA 交叉指标。

        Args:
            fast_period (int): 快周期。
            slow_period (int): 慢周期。
        """
        self.fast_period = fast_period
        self.slow_period = slow_period
        self.name = f"SMACrossover_{fast_period}_{slow_period}"

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        计算快慢 SMA 并生成交叉信号。

        Args:
            data (pd.DataFrame): 包含 "close" 价格的 DataFrame。

        Returns:
            pd.DataFrame: 增加了 SMA 和交叉信号列的 DataFrame。
        """
        fast_sma_col = f"sma_{self.fast_period}"
        slow_sma_col = f"sma_{self.slow_period}"
        data[fast_sma_col] = talib.SMA(data["close"], timeperiod=self.fast_period)
        data[slow_sma_col] = talib.SMA(data["close"], timeperiod=self.slow_period)

        # 生成交叉/死叉信号
        signal = pd.Series(0, index=data.index)
        # 黄金交叉: 快线从下方上穿慢线
        signal[
            (data[fast_sma_col] > data[slow_sma_col]) & (data[fast_sma_col].shift(1) <= data[slow_sma_col].shift(1))
        ] = 1
        # 死亡交叉: 快线从上方下穿慢线
        signal[
            (data[fast_sma_col] < data[slow_sma_col]) & (data[fast_sma_col].shift(1) >= data[slow_sma_col].shift(1))
        ] = -1
        data["sma_crossover_signal"] = signal
        return data
