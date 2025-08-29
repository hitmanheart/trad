from abc import ABC, abstractmethod
from typing import Optional

from .i_order import IOrder
from .i_portfolio import IPortfolio


class IExecution(ABC):
    """
    统一交易执行接口，定义了与任何交易场所（模拟或实盘）交互的标准。
    该接口遵循事件驱动的设计，允许发送、取消和查询订单，并获取账户信息。
    """

    @abstractmethod
    def send_order(self, order: IOrder) -> None:
        """
        发送一个新订单到交易场所。

        Args:
            order (IOrder): 要发送的订单对象。
        """
        raise NotImplementedError

    @abstractmethod
    def cancel_order(self, order_id: str) -> None:
        """
        请求取消一个已提交的订单。

        Args:
            order_id (str): 要取消的订单的唯一标识符。
        """
        raise NotImplementedError

    @abstractmethod
    def get_order_status(self, order_id: str) -> Optional[IOrder]:
        """
        查询特定订单的当前状态。

        Args:
            order_id (str): 要查询的订单的唯一标识符。

        Returns:
            Optional[IOrder]: 如果找到订单，则返回订单对象，否则返回 None。
        """
        raise NotImplementedError

    @abstractmethod
    def get_positions(self) -> IPortfolio:
        """
        获取当前账户的持仓信息。

        Returns:
            IPortfolio: 持仓组合对象。
        """
        raise NotImplementedError

    @abstractmethod
    def get_account_balance(self) -> float:
        """
        获取当前账户的可用现金余额。

        Returns:
            float: 可用现金。
        """
        raise NotImplementedError
