from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any


class BaseStrategy(ABC):
    """所有策略的抽象基类."""

    def __init__(self, config: dict) -> None:
        """初始化策略.

        Args:
            config (dict): 策略的配置, 包含 'params' 和 'symbols'.

        """
        self.config = config
        self.params = config.get("params", {})
        self.symbols = config.get("symbols", [])

    @abstractmethod
    def generate_signals(
        self,
        timestamp: datetime,
        market_snapshot: dict[str, Any],
        market_data: object,
    ) -> dict[str, float]:
        """根据市场数据生成交易信号.

        Args:
            timestamp (datetime): 当前时间戳
            market_snapshot (Dict[str, Any]): 当前时间点的市场数据快照.
            market_data (Any): 完整的历史市场数据对象.

        Returns:
            Dict[str, float]: 目标仓位字典, e.g., {'AAPL': 0.5, 'GOOG': -0.2}

        """
        raise NotImplementedError
