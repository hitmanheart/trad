from abc import ABC, abstractmethod
from typing import Any, Dict, List

from .i_trade import ITrade


class IPortfolio(ABC):
    """持仓接口定义"""

    @abstractmethod
    def __init__(self, initial_cash: float = 0.0):
        """
        初始化持仓

        Args:
            initial_cash: 初始现金
        """

    @abstractmethod
    def update_with_trades(self, trades: List[ITrade]) -> None:
        """
        通过成交更新持仓

        Args:
            trades: 成交列表
        """

    @abstractmethod
    def get_position(self, symbol: str) -> float:
        """
        获取特定股票的持仓数量

        Args:
            symbol: 股票代码

        Returns:
            持仓数量
        """

    @abstractmethod
    def get_all_positions(self) -> Dict[str, float]:
        """
        获取所有持仓

        Returns:
            股票代码到持仓数量的映射
        """

    @abstractmethod
    def get_cash(self) -> float:
        """
        获取当前现金

        Returns:
            当前现金
        """

    @abstractmethod
    def to_dict(self) -> Dict[str, Any]:
        """
        将持仓转换为字典

        Returns:
            持仓字典表示
        """
