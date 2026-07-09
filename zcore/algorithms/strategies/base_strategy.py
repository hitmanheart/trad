from abc import ABC, abstractmethod
from collections.abc import Mapping
from datetime import datetime
from typing import cast

JsonDict = dict[str, object]


class BaseStrategy(ABC):
    """所有策略的抽象基类."""

    def __init__(self, config: Mapping[str, object]) -> None:
        """初始化策略.

        Args:
            config (dict): 策略的配置, 包含 'params' 和 'symbols'.

        """
        self.config = config
        params = config.get("params", {})
        symbols = config.get("symbols", [])
        self.params: JsonDict = cast(JsonDict, params) if isinstance(params, dict) else {}
        self.symbols = cast(list[str], symbols) if isinstance(symbols, list) else []

    @abstractmethod
    def generate_signals(
        self,
        timestamp: datetime,
        market_snapshot: Mapping[str, object],
        market_data: object,
    ) -> dict[str, float]:
        """根据市场数据生成交易信号.

        Args:
            timestamp (datetime): 当前时间戳
            market_snapshot: 当前时间点的市场数据快照.
            market_data: 完整的历史市场数据对象.

        Returns:
            Dict[str, float]: 目标仓位字典, e.g., {'AAPL': 0.5, 'GOOG': -0.2}

        """
        raise NotImplementedError
