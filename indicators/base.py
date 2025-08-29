from abc import ABC, abstractmethod
import pandas as pd

class BaseIndicator(ABC):
    """
    所有技术指标的抽象基类。
    """

    @abstractmethod
    def calculate(self, data: pd.DataFrame) -> pd.DataFrame:
        """
        计算指标值并将其添加到DataFrame中。

        :param data: 包含市场数据的Pandas DataFrame，至少应包含 'open', 'high', 'low', 'close', 'volume'。
        :return: 带有新指标列的DataFrame。
        """
        pass