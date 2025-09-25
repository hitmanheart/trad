import pandas as pd

from indicators.base import BaseIndicator


class WilliamsR(BaseIndicator):
    """
    Williams %R (WR) Indicator.
    """

    def __init__(self, period: int = 14):
        """
        Initializes the Williams %R indicator.
        :param period: The look-back period.
        """
        super().__init__()
        self.period = period

    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        Calculates Williams %R.
        Returns a DataFrame with the column name 'wr_{period}'.
        """
        # 基本输入校验
        if "high" not in data.columns or "low" not in data.columns or "close" not in data.columns:
            raise ValueError("Input data must contain 'high', 'low', and 'close' columns.")

        # 最高价和最低价的滚动窗口
        high_n = data["high"].rolling(window=self.period, min_periods=self.period).max()
        low_n = data["low"].rolling(window=self.period, min_periods=self.period).min()

        # Williams %R 计算公式：WR = -100 * (HHV - Close) / (HHV - LLV)
        # 为避免除零，使用 where 处理 (high_n - low_n) == 0 的情况
        denom = high_n - low_n
        wr = -100 * (high_n - data["close"]) / denom.where(denom != 0, other=pd.NA)

        # 输出列名约定：wr_{period}
        data[f"wr_{self.period}"] = wr
        return data
