import pandas as pd
from core.strategies.base_strategy import BaseStrategy

class MockStrategy(BaseStrategy):
    """
    一个用于测试的简单模拟策略。
    它基于两个移动平均线的交叉来生成信号。
    """
    def __init__(self, config: dict):
        super().__init__(config)
        # 从参数中获取移动平均线的周期
        self.fast_ma = int(self.params.get('fast_ma', 10))
        self.slow_ma = int(self.params.get('slow_ma', 30))

    def generate_signals(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        生成交易信号。

        Args:
            data (pd.DataFrame): 包含'close'价格的市场数据。

        Returns:
            pd.DataFrame: 带有'signal'列的数据帧。
        """
        if 'close' not in data.columns:
            raise ValueError("Data must contain 'close' column.")

        signals = pd.DataFrame(index=data.index)
        signals['signal'] = 0

        # 计算移动平均线
        signals['fast_ma'] = data['close'].rolling(window=self.fast_ma, min_periods=1).mean()
        signals['slow_ma'] = data['close'].rolling(window=self.slow_ma, min_periods=1).mean()

        # 当快线上穿慢线时，产生买入信号 (1)
        signals.loc[signals['fast_ma'] > signals['slow_ma'], 'signal'] = 1.0

        # 当快线下穿慢线时，产生卖出信号 (-1)
        signals.loc[signals['fast_ma'] < signals['slow_ma'], 'signal'] = -1.0

        # 移除移动平均线数据，只保留信号
        return signals[['signal']]