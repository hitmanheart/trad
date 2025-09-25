from abc import ABC, abstractmethod
from datetime import date, datetime
from typing import Any, Dict

from .i_order import IOrder


class IPortfolio(ABC):
    """持仓接口定义"""

    @abstractmethod
    def __init__(self, initial_cash: float = 0.0):
        """
        初始化持仓

        Args:
            initial_cash: 初始现金
        """
        raise NotImplementedError

    @abstractmethod
    def update_on_fill(self, order: IOrder, execution_time: datetime, fill_quantity: float) -> None:
        """在订单成交时更新投资组合状态"""
        raise NotImplementedError

    @abstractmethod
    def get_position(self, symbol: str) -> float:
        """
        获取特定股票的持仓数量

        Args:
            symbol: 股票代码

        Returns:
            持仓数量
        """
        raise NotImplementedError

    @abstractmethod
    def get_all_positions(self) -> Dict[str, float]:
        """
        获取所有持仓

        Returns:
            股票代码到持仓数量的映射
        """
        raise NotImplementedError

    @abstractmethod
    def get_cash(self) -> float:
        """
        获取当前现金

        Returns:
            当前现金
        """
        raise NotImplementedError

    @abstractmethod
    def get_available_cash(self) -> float:
        """获取可用现金"""
        raise NotImplementedError

    @abstractmethod
    def freeze_cash(self, amount: float) -> None:
        """冻结现金"""
        raise NotImplementedError

    @abstractmethod
    def unfreeze_cash(self, amount: float) -> None:
        """解冻现金"""
        raise NotImplementedError

    @abstractmethod
    def get_available_position(self, symbol: str, current_date: date) -> float:
        """获取可卖出的持仓数量 (T+1)"""
        raise NotImplementedError

    @abstractmethod
    def freeze_position(self, symbol: str, quantity: float, current_date: date) -> None:
        """冻结持仓"""
        raise NotImplementedError

    @abstractmethod
    def unfreeze_position(self, symbol: str, quantity: float) -> None:
        """解冻持仓"""
        raise NotImplementedError

    @abstractmethod
    def create_performance_report(self) -> Dict[str, Any]:
        """生成绩效报告"""
        raise NotImplementedError

    @abstractmethod
    def to_dict(self) -> Dict[str, Any]:
        """
        将持仓转换为字典

        Returns:
            持仓字典表示
        """
        raise NotImplementedError

    @abstractmethod
    def get_decision_value(self) -> float:
        """
        获取用于决策的资金基准值。
        这个值通常用于计算目标持仓价值，默认使用初始资金作为基准。

        Returns:
            float: 决策基准值
        """
        raise NotImplementedError
