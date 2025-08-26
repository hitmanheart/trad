from abc import ABC, abstractmethod
import pandas as pd

class BaseStrategy(ABC):
    """
    所有策略的抽象基类。
    """
    def __init__(self, config: dict):
        """
        初始化策略。

        Args:
            config (dict): 策略的配置, 包含 'params'。
        """
        self.config = config
        self.params = config.get('params', {})

    @abstractmethod
    def generate_signals(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        根据市场数据生成交易信号。

        Args:
            data (pd.DataFrame): 市场数据，必须包含 'close' 列。

        Returns:
            pd.DataFrame: 包含 'signal' 列的 DataFrame。
        """
        pass