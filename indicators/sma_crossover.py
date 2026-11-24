import numpy as np
import pandas as pd
import talib

from indicators.base import BaseIndicator


class SMACrossover(BaseIndicator):
    """计算快慢两条移动平均线的交叉信号。"""

    def __init__(self, fast_period: int = 10, slow_period: int = 30):
        """初始化 SMA 交叉指标。

        Args:
            fast_period (int): 快周期。
            slow_period (int): 慢周期。

        """
        if fast_period >= slow_period:
            raise ValueError("快周期必须小于慢周期 (fast_period < slow_period)")

        self.fast_period = fast_period
        self.slow_period = slow_period
        # 指标名称应唯一且具有描述性
        self.name = f"SMACrossover_{self.fast_period}_{self.slow_period}"

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """计算快慢 SMA 并生成交叉信号。

        Args:
            data (pd.DataFrame): 包含 "close" 价格的 DataFrame。

        Returns:
            pd.DataFrame: 增加了 SMA 和交叉信号列的 DataFrame。

        """
        if "close" not in data.columns:
            raise ValueError("输入的数据 DataFrame 中必须包含 'close' 列")

        # 定义列名以避免魔术字符串
        fast_sma_col = f"sma_{self.fast_period}"
        slow_sma_col = f"sma_{self.slow_period}"
        signal_col = f"{self.name}_signal"

        # 计算快慢移动平均线
        close_values = np.asarray(data["close"], dtype=np.float64)
        data[fast_sma_col] = talib.SMA(close_values, timeperiod=self.fast_period)
        data[slow_sma_col] = talib.SMA(close_values, timeperiod=self.slow_period)

        # 初始化信号列
        data[signal_col] = 0

        # 生成金叉信号 (快线上穿慢线)
        golden_cross = (data[fast_sma_col] > data[slow_sma_col]) & (
            data[fast_sma_col].shift(1) <= data[slow_sma_col].shift(1)
        )
        data.loc[golden_cross, signal_col] = 1

        # 生成死叉信号 (快线下穿慢线)
        death_cross = (data[fast_sma_col] < data[slow_sma_col]) & (
            data[fast_sma_col].shift(1) >= data[slow_sma_col].shift(1)
        )
        data.loc[death_cross, signal_col] = -1

        return data

    def get_signal(self, data: pd.DataFrame) -> pd.Series:
        """在计算后返回信号列。

        Args:
            data (pd.DataFrame): 已通过 calculate() 方法处理的 DataFrame。

        Returns:
            pd.Series: 信号列。

        """
        signal_col = f"{self.name}_signal"
        if signal_col not in data.columns:
            # 如果信号尚未计算，则先进行计算
            data = self.calculate(data)
        return data[signal_col]
